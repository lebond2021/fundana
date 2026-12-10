"""跨端点校验（§16.1）：每日用第二来源复核 NAV，抽样深检历史，比对阶段收益。

纪律（照抄架构书，不得放宽）：
- NAV 容差三档：pass / soft / mismatch（见 tolerance_validation.json）。
- 收益容差 abs<=0.5pp OR rel<=5%（基数 <1pp 时只用绝对差）。
- 日期语义与数值语义分开：先确认"两侧是否指向同一交易日"，再做数值容差。
  相邻交易日数值相同只能作为日期异常的**辅助证据**，不能证明真实净值日期。
- 每一行都归属一个 validation_batch（一次 daily / 一次抽样 = 一个批次）；
  发布门禁只读当前 screen_run 对应的批次，不再按业务日猜。
- 同日多轮运行各写各的批次，汇总默认只取当日最后一个批次，避免重复累计。
- basis 为空的历史行明确归为 legacy，不得算作"同日严格校验通过"。
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Iterable

from .. import cn_calendar, db, fundtypes

DEFAULT_NAV_ABS = 0.001
DEFAULT_NAV_REL = 0.01
# 严格档（pass）：影子测试 tolerance_validation.json 的 R4 就是这三个数
DEFAULT_NAV_ABS_STRICT = 0.0005
DEFAULT_NAV_REL_STRICT = 0.001
DEFAULT_NAV_ABS_STRICT_CAP = 0.002
DEFAULT_RET_ABS_PP = 0.5
DEFAULT_RET_REL = 0.05
DEFAULT_SOFT_LAG_DAYS = 5

# 供应商归属：判断"跨源"必须看真实返回数据的供应商，不能看接口名像不像。
VENDORS = {
    "em_pzd": "eastmoney", "em_lsjz": "eastmoney", "em_status_snapshot": "eastmoney",
    "em_nav_snapshot": "eastmoney", "em_b1": "eastmoney", "em_b1_prev": "eastmoney",
    "dj_nav": "danjuan", "tx_nav": "tencent", "tx_index_kline": "tencent",
    "sn_nav": "sina", "ths_nav": "ths", "csrc_lifecycle": "csrc",
}

# 独立性五级（Stage 6.1 §八）：不同 vendor 只能证明"获取路径不同"，不能证明上游独立。
# 顺序即强弱；只有 independent_channel 及以上才算真正的跨源证据。
SAME_VENDOR = "same_vendor"
DIFFERENT_VENDOR_UNVERIFIED = "different_vendor_unverified"
INDEPENDENT_CHANNEL = "independent_channel"
VERIFIED_INDEPENDENT_UPSTREAM = "verified_independent_upstream"
UNKNOWN_LINEAGE = "unknown_lineage"

INDEPENDENCE_LEVELS = (SAME_VENDOR, DIFFERENT_VENDOR_UNVERIFIED, INDEPENDENT_CHANNEL,
                       VERIFIED_INDEPENDENT_UPSTREAM, UNKNOWN_LINEAGE)
INDEPENDENCE_RANK = {SAME_VENDOR: 0, DIFFERENT_VENDOR_UNVERIFIED: 1,
                     INDEPENDENT_CHANNEL: 2, VERIFIED_INDEPENDENT_UPSTREAM: 3,
                     UNKNOWN_LINEAGE: -1}
CROSS_SOURCE_MIN_RANK = INDEPENDENCE_RANK[INDEPENDENT_CHANNEL]
# 数值命中"另一个交易日"只在邻近窗口内才算日期错位线索（见 check_daily）。
ALT_WINDOW_DAYS = 10

# 官方披露渠道（管理人 -> 监管报送），与商业聚合渠道不是同一条获取链路。
# EID = 证监会基金电子披露网站（eid.csrc.gov.cn），source id 约定 csrc_* / eid_*。
OFFICIAL_VENDORS = frozenset({"csrc"})
OFFICIAL_PREFIXES = ("csrc_", "eid_")
# eid 不并入 csrc：两个官方库（证监会备案 vs 基金电子披露）各自独立报送，
# 谁也不是谁的副本，合并会让 csrc_lifecycle vs eid_nav 被误判成 same_vendor。
VENDOR_ALIASES = {"em": "eastmoney", "dj": "danjuan", "tx": "tencent",
                  "sn": "sina", "cb": "chinabond"}

# 日期语义分类（A2）：只有 same_day 允许进数值分母。
DATE_CLASSES = ("same_day", "date_shift_confirmed", "date_shift_suspected",
                "stale", "undetermined", "date_lag", "missing", "legacy",
                "period_return")


def _tol(cfg) -> dict[str, float]:
    v = (cfg.get("validation", default={}) or {}) if cfg is not None else {}
    return {
        "nav_abs": float(v.get("nav_abs", DEFAULT_NAV_ABS)),
        "nav_rel": float(v.get("nav_rel", DEFAULT_NAV_REL)),
        "ret_abs_pp": float(v.get("return_abs_pp", DEFAULT_RET_ABS_PP)),
        "ret_rel": float(v.get("return_rel", DEFAULT_RET_REL)),
        "soft_lag": int(v.get("nav_date_soft_lag_days", DEFAULT_SOFT_LAG_DAYS)),
        # nav_strict_enabled=false 时退回旧的二档判定（只为兼容与对照，生产默认开）
        "nav_strict": (
            (float(v.get("nav_abs_strict", DEFAULT_NAV_ABS_STRICT)),
             float(v.get("nav_rel_strict", DEFAULT_NAV_REL_STRICT)),
             float(v.get("nav_abs_strict_cap", DEFAULT_NAV_ABS_STRICT_CAP)))
            if bool(v.get("nav_strict_enabled", True)) else None),
    }


def compare(a: float | None, b: float | None, abs_tol: float, rel_tol: float,
            strict: tuple[float, float, float] | None = None) -> tuple[str, float | None, float | None]:
    """返回 (status, delta_abs, delta_rel)。missing 与 real_zero 必须分开。

    strict=(abs, rel, cap) 时启用三档：pass / soft / mismatch。soft 表示"在旧容差内但
    不够严"，调用方必须把它与 pass 分开计数，绝不能再当成通过。
    """
    if a is None and b is None:
        return "missing", None, None
    if a is None:
        return "missing_a", None, None
    if b is None:
        return "missing_b", None, None
    delta = abs(float(a) - float(b))
    rel = (delta / abs(float(b))) if float(b) else None
    ok = delta <= abs_tol or (rel is not None and rel <= rel_tol)
    if not ok:
        return "mismatch", delta, rel
    if strict:
        s_abs, s_rel, s_cap = strict
        if delta <= s_abs or (rel is not None and rel <= s_rel and delta <= s_cap):
            return "pass", delta, rel
        return "soft", delta, rel
    return "pass", delta, rel


def _tol_label(tol: dict[str, Any]) -> str:
    """把实际生效的容差写进每一行，事后能复现判定（审计要求"规则与实测一致"）。"""
    base = "nav_abs %.4f|nav_rel %.4f" % (tol["nav_abs"], tol["nav_rel"])
    strict = tol.get("nav_strict")
    if not strict:
        return base
    return base + "|pass_abs %.4f|pass_rel %.4f|pass_cap %.4f" % strict


def vendor_of(source: str | None) -> str:
    """接口/源 id -> 实际供应商。未知源退化为前缀，宁可少判跨源，也不虚报。"""
    s = (source or "").strip()
    if not s:
        return ""
    if s in VENDORS:
        return VENDORS[s]
    return s.split("_")[0]


_NOTE_PAIR_RE = re.compile(r"(?P<key>[A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?P<val>[^\s;,，；()（）]+)")
_MISSING_UPSTREAM = frozenset({"", "-", "?", "unknown", "none", "null", "n/a"})


@dataclass(frozen=True)
class IndependenceEvidence:
    """一条 source 在 registry 里留下的独立性证据（只解析 note，不发请求）。"""

    source_id: str = ""
    upstream: str = ""
    verified: bool = False
    channel: bool = False
    official: bool = False


def _sources_map(sources) -> dict[str, Any]:
    """接受 None / {sid: SourceSpec} / Config（.sources），其余一律当空表。"""
    if sources is None:
        return {}
    if isinstance(sources, dict):
        return sources
    inner = getattr(sources, "sources", None)
    return inner if isinstance(inner, dict) else {}


def _note_of(source_id: str, sources=None) -> str:
    spec = _sources_map(sources).get((source_id or "").strip())
    if spec is None:
        return ""
    if isinstance(spec, dict):
        return str(spec.get("note") or "")
    return str(getattr(spec, "note", "") or "")


def parse_independence_note(note: str | None) -> dict[str, str]:
    """解析 note 里的独立性约定：upstream=<name>、independence=verified|channel。

    只认这两个键，值大小写不敏感；重复键取第一次出现（人工核对的第一条结论
    不应被后面的描述性文字覆盖）。解析不到返回空 dict，由调用方按规则降级。
    """
    out: dict[str, str] = {}
    for m in _NOTE_PAIR_RE.finditer(note or ""):
        key = m.group("key").lower()
        if key in ("upstream", "independence") and key not in out:
            out[key] = m.group("val").strip().strip("'\"")
    return out


def _is_official_source(source_id: str) -> bool:
    """官方披露渠道：csrc 供应商，或 csrc_* / eid_* 约定的 EID 单列源。"""
    sid = (source_id or "").strip().lower()
    if not sid:
        return False
    if sid in VENDORS:
        return VENDORS[sid] in OFFICIAL_VENDORS
    if sid.startswith(OFFICIAL_PREFIXES):
        return True
    prefix = sid.split("_")[0]
    return VENDOR_ALIASES.get(prefix, prefix) in OFFICIAL_VENDORS


def _vendor_key(source_id: str, sources=None) -> str:
    """独立性判定用的 vendor；无法确认来源时返回 ""（-> unknown_lineage）。

    与 vendor_of 的区别：vendor_of 对未知源退化为前缀（写报表列用，宁可少判），
    这里只认三种确定来源——VENDORS 表、官方披露前缀、registry 里登记过的源。
    未登记的前缀不构成"同一供应商"的证据。
    """
    sid = (source_id or "").strip()
    if not sid:
        return ""
    if sid in VENDORS:
        return VENDORS[sid]
    if _is_official_source(sid):
        prefix = sid.split("_")[0].lower()
        return VENDOR_ALIASES.get(prefix, prefix)
    if sid in _sources_map(sources):
        prefix = sid.split("_")[0].lower()
        return VENDOR_ALIASES.get(prefix, prefix)
    return ""


def independence_evidence(source_id: str, sources=None) -> IndependenceEvidence:
    """读取单侧 source 的独立性证据（registry note + 官方渠道约定）。"""
    sid = (source_id or "").strip()
    if not sid:
        return IndependenceEvidence()
    tokens = parse_independence_note(_note_of(sid, sources))
    upstream = (tokens.get("upstream") or "").strip().lower()
    if upstream in _MISSING_UPSTREAM:
        upstream = ""
    flag = (tokens.get("independence") or "").strip().lower()
    return IndependenceEvidence(source_id=sid, upstream=upstream,
                                verified=flag == "verified", channel=flag == "channel",
                                official=_is_official_source(sid))


def independence_of(source_a: str | None, source_b: str | None, sources=None) -> str:
    """Stage 6.1 §八：五级独立性判定（只读 registry note，不发网络请求）。

    规则（顺序即优先级）：
      1) 同一 source / 同一 vendor                 -> same_vendor
      2) 任一侧 vendor 无法确认（空 / 未登记）       -> unknown_lineage
      3) 两侧都声明 upstream：不同 -> verified，相同 -> different_vendor_unverified
      4) 任一侧声明 independence=verified          -> verified_independent_upstream
      5) 一侧是官方披露渠道（csrc / EID），
         或任一侧声明 independence=channel          -> independent_channel
      6) 其余不同 vendor                           -> different_vendor_unverified

    "不同 vendor" 只是 different_vendor_unverified 的必要条件，不是独立证据：
    Stage 6 §3 实测腾讯/蛋卷与东财同日值逐位一致，上游关系未知。两侧声明了
    同一个 upstream 时直接降级——不同域名只是同一上游的封装；这条比任何
    independence 标记都硬，所以放在 verified 之前。
    """
    a, b = (source_a or "").strip(), (source_b or "").strip()
    if not a or not b:
        return UNKNOWN_LINEAGE
    if a == b:
        return SAME_VENDOR
    va, vb = _vendor_key(a, sources), _vendor_key(b, sources)
    if not va or not vb:
        return UNKNOWN_LINEAGE
    if va == vb:
        return SAME_VENDOR
    ea, eb = independence_evidence(a, sources), independence_evidence(b, sources)
    if ea.upstream and eb.upstream:
        if ea.upstream != eb.upstream:
            return VERIFIED_INDEPENDENT_UPSTREAM
        return DIFFERENT_VENDOR_UNVERIFIED
    if ea.verified or eb.verified:
        return VERIFIED_INDEPENDENT_UPSTREAM
    if ea.official != eb.official:
        return INDEPENDENT_CHANNEL
    if ea.channel or eb.channel:
        return INDEPENDENT_CHANNEL
    return DIFFERENT_VENDOR_UNVERIFIED


def pair_kind_from_independence(level: str) -> str:
    """五级 -> 旧报表两值口径；只有 >= independent_channel 才算 cross_source。"""
    return ("cross_source"
            if INDEPENDENCE_RANK.get(level, -1) >= CROSS_SOURCE_MIN_RANK
            else "same_source")


def pair_kind_of(source_a: str | None, source_b: str | None, sources=None) -> str:
    """兼容旧报表口径的薄封装：same_source / cross_source（见 independence_of）。

    旧实现把"不同 vendor"直接当 cross_source：蛋卷请求失败降级到东财 lsjz 时
    确实救回了同源误判，但反向又把蛋卷/腾讯当成了独立上游。Stage 6 §3 已证实
    它们与东财同日值逐位一致、上游关系未知，只能算 different_vendor_unverified。
    """
    return pair_kind_from_independence(independence_of(source_a, source_b, sources))


def _check_id(fcode: str, field: str, business_date: str, source_a: str, source_b: str,
              batch_id: str | None = None) -> str:
    raw = "|".join([fcode, field, business_date, source_a, source_b, batch_id or ""])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _has_table(conn, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                        (name,)).fetchone() is not None


def _persist(conn, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    conn.executemany(
        "INSERT OR REPLACE INTO nav_cross_check(check_id, business_date, fcode, source_a, source_b,"
        " field, value_a, value_b, delta_abs, delta_rel, tolerance, status, detail_json, checked_at,"
        " pair_kind, basis, date_a, date_b, batch_id, run_id, date_class, source_vendor_b)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(r["check_id"], r["business_date"], r["fcode"], r["source_a"], r["source_b"], r["field"],
          r["value_a"], r["value_b"], r["delta_abs"], r["delta_rel"], r["tolerance"], r["status"],
          r.get("detail_json"), r["checked_at"], r.get("pair_kind"), r.get("basis"),
          r.get("date_a"), r.get("date_b"), r.get("batch_id"), r.get("run_id"),
          r.get("date_class"), r.get("source_vendor_b")) for r in rows])
    conn.commit()
    return len(rows)


# ---------------------------------------------------------------------------
# 校验批次（A1）：发布门禁只认"本轮"的批次
# ---------------------------------------------------------------------------

def auto_batch_id(kind: str, business_date: str, run_id: str | None = None) -> str:
    raw = "|".join([kind, business_date or "", run_id or ""])
    return "%s-%s" % (kind, hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16])


def ensure_batch(conn, batch_id: str, *, kind: str, business_date: str,
                 run_id: str | None = None, screen_run_id: str | None = None,
                 nav_as_of: str | None = None) -> str:
    if not _has_table(conn, "validation_batch"):
        return batch_id
    conn.execute(
        "INSERT OR IGNORE INTO validation_batch(batch_id, run_id, screen_run_id, business_date,"
        " nav_as_of, kind, status, rows, started_at) VALUES(?,?,?,?,?,?, 'running', 0, ?)",
        (batch_id, run_id, screen_run_id, business_date, nav_as_of, kind, db.now_iso()))
    if nav_as_of:
        # 净值日是 runcontext.build 之后才知道的，批次先建后补；已写过就不覆盖。
        conn.execute("UPDATE validation_batch SET nav_as_of=? WHERE batch_id=?"
                     " AND (nav_as_of IS NULL OR nav_as_of='')", (nav_as_of, batch_id))
    if screen_run_id:
        conn.execute("UPDATE validation_batch SET screen_run_id=? WHERE batch_id=?"
                     " AND (screen_run_id IS NULL OR screen_run_id='')",
                     (screen_run_id, batch_id))
    conn.commit()
    return batch_id


def finish_batch(conn, batch_id: str, rows: int, status: str = "completed",
                 detail: dict[str, Any] | None = None) -> None:
    if not batch_id or not _has_table(conn, "validation_batch"):
        return
    conn.execute(
        "UPDATE validation_batch SET status=?, rows=?, finished_at=?, detail_json=?"
        " WHERE batch_id=?",
        (status, int(rows), db.now_iso(),
         json.dumps(detail, ensure_ascii=False) if detail else None, batch_id))
    conn.commit()


def attach_batch_screen_run(conn, run_id: str, screen_run_id: str | None,
                            kind: str | None = None) -> int:
    """把本轮的校验批次绑到 screen_run 上（发布门禁按它取证据）。"""
    if not run_id or not screen_run_id or not _has_table(conn, "validation_batch"):
        return 0
    sql = ("UPDATE validation_batch SET screen_run_id=? WHERE run_id=?"
           " AND screen_run_id IS NULL")
    params: list[Any] = [screen_run_id, run_id]
    if kind:
        sql += " AND kind=?"
        params.append(kind)
    cur = conn.execute(sql, params)
    conn.commit()
    return cur.rowcount or 0


def batch_for_run(conn, run_id: str | None, screen_run_id: str | None = None,
                  kind: str = "daily") -> dict[str, Any] | None:
    """按 screen_run_id 优先、run_id 次之，取本轮校验批次。"""
    if not _has_table(conn, "validation_batch"):
        return None
    if screen_run_id:
        row = conn.execute(
            "SELECT * FROM validation_batch WHERE screen_run_id=? AND kind=?"
            " ORDER BY started_at DESC LIMIT 1", (screen_run_id, kind)).fetchone()
        if row:
            return dict(row)
    if run_id:
        row = conn.execute(
            "SELECT * FROM validation_batch WHERE run_id=? AND kind=?"
            " ORDER BY started_at DESC LIMIT 1", (run_id, kind)).fetchone()
        if row:
            return dict(row)
    return None


def _snap_date(md: str | None, business_date: str):
    """把快照里的 MM-DD 还原成完整日期（跨年时回退一年）。"""
    if not md:
        return None
    parts = str(md).split("-")
    if len(parts) < 2:
        return None
    try:
        bd = date.fromisoformat(business_date[:10])
        cand = date(bd.year, int(parts[-2]), int(parts[-1]))
    except (ValueError, TypeError):
        return None
    if cand > bd:
        cand = date(bd.year - 1, cand.month, cand.day)
    return cand


def _raw_snapshot_dates(conn, rows) -> tuple[dict[str, str], int]:
    """从 E3 快照的原始响应里取每只基金的净值日期（MM-DD）。

    快照行的 raw_sha256 指向本次采集的原始响应，响应第 5 列就是该基金的净值
    日期。采集 upsert 曾经漏更新 nav_date_md（F-24），库里的日期可能落后于同
    一条原始响应——这里以原始响应为日期证据，并把库内陈旧行单独计数，避免把
    「自己写旧了」判成供应商日期错位。

    返回 (dates, stale)：dates[code]=MM-DD；stale=库内日期与原始响应不一致的行数。
    取不到原始对象（raw 已清理）时返回 ({}, 0)，退回库内日期。
    """
    if not _has_table(conn, "raw_object"):
        return {}, 0
    shas = sorted({r["raw_sha256"] for r in rows if r["raw_sha256"]})
    if not shas:
        return {}, 0
    from ..fetch import parsers as _parsers
    dates: dict[str, str] = {}
    for sha in shas:
        got = conn.execute("SELECT bytes_gz FROM raw_object WHERE sha256=?",
                           (sha,)).fetchone()
        if not got:
            continue
        try:
            import gzip
            body = gzip.decompress(bytes(got["bytes_gz"])).decode("utf-8", "replace")
            parsed = _parsers.parse_status(body)
        except Exception:
            continue
        for rec in parsed.get("rows") or []:
            md = (rec.get("nav_date_md") or "").strip()
            if md:
                dates[str(rec["code"])] = md
    stale = 0
    for r in rows:
        md = dates.get(r["code"])
        if md and (r["nav_date_md"] or "").strip() != md:
            stale += 1
    return dates, stale


def _third_party_confirms(conn, code: str, nav_date: str | None,
                          value: float | None) -> bool:
    """同一净值是否被另一家供应商的记录独立证实。

    目前库里只有东财系来源（em_b1/em_b1_prev/em_pzd），所以恒为 False；
    保留这个判定是为了让 date_shift_confirmed 只有一个入口：必须有第三方
    同日同值记录。数值相等本身只能算疑似（债基连续多日净值相同并不罕见）。
    """
    if not nav_date or value is None:
        return False
    row = conn.execute(
        "SELECT 1 FROM fund_nav_daily WHERE fcode=? AND nav_date=? AND unit_nav=?"
        " AND COALESCE(nav_source,'') NOT IN ('em_b1','em_b1_prev','em_pzd') LIMIT 1",
        (code, nav_date, value)).fetchone()
    return bool(row)


def check_daily(conn, business_date: str, cfg=None, run_id: str | None = None,
                batch_id: str | None = None,
                nav_as_of: str | None = None) -> dict[str, Any]:
    """E3 申赎状态快照 vs B1 净值快照：同一业务日的单位净值与净值日期。

    两个源都是单请求全市场，比对不需要额外网络请求。比对范围限定在**本期
    universe（债券型）**：拿 27,929 只全市场去比 7,365 只债基，只会产出 2 万条
    无意义的 missing_b，把真正的口径分歧淹没掉。

    判定顺序（A2）：先确定同日可比性，再判数值。
      1. 快照日期在库里有同日净值 -> 数值比较；
         若同日不通过、而数值与另一交易日相同/在 pass 容差内 -> 日期错位，不是数值冲突；
      2. 同日没有净值、但数值命中另一交易日 -> 日期错位（confirmed/suspected）；
      3. 快照日早于库内最新净值日且数值对不上 -> stale；
      4. 其余 -> undetermined。
    """
    tol = _tol(cfg)
    bid = batch_id or auto_batch_id("daily", business_date, run_id)
    ensure_batch(conn, bid, kind="daily", business_date=business_date, run_id=run_id,
                 nav_as_of=nav_as_of)
    now = db.now_iso()
    clause, tparams = fundtypes.where(cfg=cfg, column="f.type_group")
    rows = conn.execute(
        "SELECT s.code, s.unit_nav AS a_nav, s.nav_date_md, s.raw_sha256,"
        "       f.type_text"
        " FROM src_snapshot_status s"
        f" JOIN fund f ON f.fcode = s.code AND {clause}"
        " WHERE s.business_date = ?", (*tparams, business_date)).fetchall()
    # E3 只给 MM-DD，必须还原成完整日期再与 B1 的 nav_date 精确 JOIN。
    stored_dates = {r["code"]: _snap_date(r["nav_date_md"], business_date) for r in rows}
    # F-24：快照行的 raw_sha256 指向采集时的原始响应，第 5 列才是该基金的真实
    # 净值日期。库内 nav_date_md 可能被同日重跑写旧，因此优先用原始响应的日期，
    # 并把「库内日期与原始响应不一致」的行数单独上报（stale_snapshot_date）。
    raw_md, stale_snapshot_date = _raw_snapshot_dates(conn, rows)
    snap_dates: dict[str, Any] = {}
    date_sources: dict[str, str] = {}
    for r in rows:
        code = r["code"]
        rd = _snap_date(raw_md.get(code), business_date) if raw_md.get(code) else None
        if rd is not None:
            snap_dates[code] = rd
            date_sources[code] = "raw"
        elif stored_dates.get(code) is not None:
            snap_dates[code] = stored_dates[code]
            date_sources[code] = "stored"
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS _cross_snap(fcode TEXT PRIMARY KEY, nav_date TEXT)")
    conn.execute("DELETE FROM _cross_snap")
    conn.executemany("INSERT OR REPLACE INTO _cross_snap(fcode, nav_date) VALUES(?,?)",
                     [(c, d.isoformat()) for c, d in snap_dates.items() if d])
    exact_nav = {r["fcode"]: r["unit_nav"] for r in conn.execute(
        "SELECT s.fcode, n.unit_nav FROM _cross_snap s"
        " JOIN fund_nav_daily n ON n.fcode=s.fcode AND n.nav_date=s.nav_date")}
    latest = {r["fcode"]: r["nav_date"] for r in conn.execute(
        "SELECT fcode, MAX(nav_date) AS nav_date FROM fund_nav_daily"
        " WHERE fcode IN (SELECT fcode FROM _cross_snap) GROUP BY fcode")}
    latest_nav = {r["fcode"]: r["unit_nav"] for r in conn.execute(
        "SELECT n.fcode, n.unit_nav FROM fund_nav_daily n"
        " JOIN (SELECT fcode, MAX(nav_date) AS d FROM fund_nav_daily"
        "       WHERE fcode IN (SELECT fcode FROM _cross_snap) GROUP BY fcode) m"
        " ON m.fcode=n.fcode AND m.d=n.nav_date")}
    # 数值精确命中"另一个交易日"：这是日期错位最硬的证据（不是推断）。
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS _cross_a("
                 "fcode TEXT PRIMARY KEY, snap_date TEXT, a_nav REAL)")
    conn.execute("DELETE FROM _cross_a")
    conn.executemany("INSERT OR REPLACE INTO _cross_a(fcode, snap_date, a_nav) VALUES(?,?,?)",
                     [(r["code"], snap_dates[r["code"]].isoformat(), r["a_nav"])
                      for r in rows if snap_dates.get(r["code"]) and r["a_nav"] is not None])
    # 只认"邻近交易日"的数值命中：净值 1.0000 这类值在多年里反复出现，
    # 不加窗口会把 2016 年的同一数值当成 2026 年的日期错位（12-09 生产批次里
    # 28 条 date_shift 全是这种跨年同月同日命中）。窗口取 ±ALT_WINDOW_DAYS 个自然日。
    alt_hits: dict[str, list[str]] = {}
    for r in conn.execute(
            "SELECT a.fcode, n.nav_date FROM _cross_a a"
            " JOIN fund_nav_daily n ON n.fcode=a.fcode AND n.unit_nav=a.a_nav"
            " WHERE n.nav_date <> a.snap_date"
            "   AND ABS(julianday(n.nav_date) - julianday(a.snap_date)) <= ?"
            " ORDER BY ABS(julianday(n.nav_date) - julianday(a.snap_date)) ASC",
            (ALT_WINDOW_DAYS,)):
        alt_hits.setdefault(r[0], []).append(r[1])

    out: list[dict[str, Any]] = []
    same_day = soft = ambiguous = 0
    for r in rows:
        code = r["code"]
        a_nav = r["a_nav"]
        sd = snap_dates.get(code)
        date_source = date_sources.get(code, "missing")
        has_exact = code in exact_nav
        b_nav = exact_nav.get(code)
        latest_d = latest.get(code)
        latest_v = latest_nav.get(code)
        date_a = sd.isoformat() if sd else None
        date_b = date_a if has_exact else latest_d
        delta = rel = None
        note: dict[str, Any] = {}
        date_class = "undetermined"
        # 快照日期落在非交易日（周末/休市）→ 该日期不可能有正式净值，属于
        # "日期字段不可用"，不是日期错位。12-09 生产批次 20 条 date_shift 抽样里
        # 9 条 date_a 是周末（2026-09-27 周日、2026-03-08 周日、2026-06-27 周六…），
        # 它们此前被判成"数值命中另一交易日"，实质是快照 MM-DD 字段本身不可信。
        # 货币基金按自然日披露万份收益，不做这条约束。
        non_trading = bool(sd and not cn_calendar.is_trading_day(sd)
                           and "货币" not in (r["type_text"] or ""))
        if non_trading:
            note["snapshot_date_not_trading"] = True
        # 非交易日且没有任何"数值命中另一交易日"的线索 → 只能记日期字段不可用；
        # 但数值精确命中另一交易日是更强的错位证据，走下面的 date_shift 分支。
        if a_nav is not None and non_trading and not (alt_hits.get(code) or []):
            status, basis = "undetermined", "non_trading_snapshot_date"
            date_class = "undetermined"
            note["reason"] = "snapshot_date_not_trading"
            note["snapshot_date"] = date_a
        elif a_nav is None:
            status, delta, rel = compare(a_nav, b_nav if has_exact else latest_v,
                                         tol["nav_abs"], tol["nav_rel"])
            basis = "value_only"
            date_class = "missing" if status.startswith("missing") else "same_day"
        elif has_exact:
            status, delta, rel = compare(a_nav, b_nav, tol["nav_abs"], tol["nav_rel"],
                                         tol.get("nav_strict"))
            basis = "same_day"
            date_class = "same_day"
            alt = alt_hits.get(code) or []
            if status == "pass":
                same_day += 1
                if alt:
                    # 同日通过、但数值恰好也等于另一交易日：数值结论仍然成立，
                    # 只是日期归属不唯一，单独计数供报告披露，不改判。
                    ambiguous += 1
                    note["ambiguous_equal_dates"] = alt[:5]
            elif alt:
                # 同日不通过（soft 或 mismatch），但数值精确等于另一交易日。
                # 数值相等只是疑似日期错位：债基连续多日净值相同很常见，只有第三
                # 方同日同值记录才能升级为「已证实」（A2 证据分级）。
                status, basis = "date_shift", "same_day_label_conflict"
                if _third_party_confirms(conn, code, alt[0], a_nav):
                    date_class = "date_shift_confirmed"
                    note["evidence"] = "third_party_same_value"
                else:
                    date_class = "date_shift_suspected"
                    note["evidence"] = "value_only"
                note["value_matches_nav_date"] = alt[0]
                note["value_matches_other_dates"] = alt[:5]
                note["same_day_value"] = b_nav
            elif status == "soft":
                soft += 1
            elif (latest_d and sd and latest_d > sd.isoformat() and latest_v is not None
                  and compare(a_nav, latest_v, tol["nav_abs"], tol["nav_rel"],
                              tol.get("nav_strict"))[0] == "pass"):
                # 容差内命中最新日：疑似日期错位，不能据此改日期或判通过。
                status, basis = "date_shift", "same_day_label_conflict"
                date_class = "date_shift_suspected"
                note["value_matches_nav_date"] = latest_d
                note["latest_nav"] = latest_v
        elif sd is None:
            status, basis = "undetermined", "no_snapshot_date"
            date_class = "undetermined"
        else:
            alt = alt_hits.get(code) or []
            if alt:
                status, basis = "date_shift", "shifted"
                if _third_party_confirms(conn, code, alt[0], a_nav):
                    date_class = "date_shift_confirmed"
                    note["evidence"] = "third_party_same_value"
                else:
                    date_class = "date_shift_suspected"
                    note["evidence"] = "value_only"
                note["value_matches_nav_date"] = alt[0]
                note["value_matches_other_dates"] = alt[:5]
            elif (latest_v is not None
                  and compare(a_nav, latest_v, tol["nav_abs"], tol["nav_rel"],
                              tol.get("nav_strict"))[0] == "pass"):
                status, basis = "date_shift", "shifted"
                date_class = "date_shift_suspected"
                note["value_matches_nav_date"] = latest_d
                note["latest_nav"] = latest_v
            elif latest_d and latest_d > sd.isoformat():
                status, basis = "stale", "stale"
                date_class = "stale"
                note["latest_nav_date"] = latest_d
                note["latest_nav"] = latest_v
            else:
                status, basis = "undetermined", "no_nav"
                date_class = "undetermined"
        det = {"status_snapshot_date": r["nav_date_md"],
               "date_source": date_source,
               "snap_date": date_a, "nav_daily_date": date_b,
               "basis": basis, "pair_kind": "same_source",
               "date_class": date_class, "batch_id": bid}
        det.update(note)
        detail = None if status == "pass" else json.dumps(det, ensure_ascii=False)
        out.append({"check_id": _check_id(code, "unit_nav", business_date,
                                          "em_status_snapshot", "em_nav_snapshot", bid),
                    "business_date": business_date, "fcode": code,
                    "source_a": "em_status_snapshot", "source_b": "em_nav_snapshot",
                    "field": "unit_nav", "value_a": a_nav, "value_b": b_nav,
                    "delta_abs": delta, "delta_rel": rel,
                    "tolerance": _tol_label(tol),
                    "status": status, "detail_json": detail, "checked_at": now,
                    "pair_kind": "same_source", "basis": basis,
                    "date_a": date_a, "date_b": date_b, "batch_id": bid, "run_id": run_id,
                    "date_class": date_class,
                    "source_vendor_b": vendor_of("em_nav_snapshot")})
        if r["nav_date_md"]:
            date_status = "pass" if has_exact else "soft_lag"
            date_cls = "same_day" if has_exact else (
                date_class if date_class.startswith("date_shift")
                else ("stale" if date_class == "stale" else "date_lag"))
            out.append({"check_id": _check_id(code, "nav_date", business_date,
                                              "em_status_snapshot", "em_nav_snapshot", bid),
                        "business_date": business_date, "fcode": code,
                        "source_a": "em_status_snapshot", "source_b": "em_nav_snapshot",
                        "field": "nav_date", "value_a": None, "value_b": None,
                        "delta_abs": None, "delta_rel": None,
                        "tolerance": "exact",
                        "status": date_status,
                        "detail_json": json.dumps(
                            {"status_snapshot_date": r["nav_date_md"],
                             "date_source": date_source,
                             "snap_date": date_a, "nav_daily_date": date_b,
                             "basis": "same_day" if has_exact else basis,
                             "pair_kind": "same_source", "date_class": date_cls,
                             "batch_id": bid},
                            ensure_ascii=False),
                        "checked_at": now,
                        "pair_kind": "same_source",
                        "basis": "same_day" if has_exact else basis,
                        "date_a": date_a, "date_b": date_b, "batch_id": bid, "run_id": run_id,
                        "date_class": date_cls,
                        "source_vendor_b": vendor_of("em_nav_snapshot")})
    # 同一批次重跑必须先清掉本批旧结论（其他批次/历史行不受影响）。
    conn.execute("DELETE FROM nav_cross_check WHERE batch_id=? AND source_a=? AND source_b=?",
                 (bid, "em_status_snapshot", "em_nav_snapshot"))
    written = _persist(conn, out)
    nav_rows = [r for r in out if r["field"] == "unit_nav"]
    by_class: dict[str, int] = {}
    for r in nav_rows:
        by_class[r["date_class"]] = by_class.get(r["date_class"], 0) + 1
    res = {"business_date": business_date, "batch_id": bid, "written": written, "rows": written,
           "funds": len(rows), "pass": sum(1 for r in out if r["status"] == "pass"),
           "mismatch": sum(1 for r in out if r["status"] == "mismatch"),
           "soft": soft,
           "soft_lag": sum(1 for r in out if r["status"] == "soft_lag"),
           "date_shift": sum(1 for r in nav_rows if r["status"] == "date_shift"),
           "date_shift_confirmed": by_class.get("date_shift_confirmed", 0),
           "date_shift_suspected": by_class.get("date_shift_suspected", 0),
           "stale": sum(1 for r in nav_rows if r["status"] == "stale"),
           "undetermined": sum(1 for r in nav_rows if r["status"] == "undetermined"),
           # 兼容别名：历史上 date_lag 就是 date_shift 的计数（保持旧报表口径）
           "date_lag": sum(1 for r in nav_rows if r["status"] == "date_shift"),
           # 新增：日期归属无法定位的 nav_date 行（date_class='date_lag'）
           "date_lag_class": sum(1 for r in nav_rows if r["date_class"] == "date_lag"),
           "same_day": same_day,
           "same_day_ratio": (same_day / len(rows)) if rows else None,
           "missing": sum(1 for r in out if r["status"].startswith("missing")),
           "stale_snapshot_date": stale_snapshot_date,
           "ambiguous_equal_dates": ambiguous,
           "date_source": {"raw": sum(1 for v in date_sources.values() if v == "raw"),
                           "stored": sum(1 for v in date_sources.values() if v == "stored")},
           "date_class": by_class}
    finish_batch(conn, bid, written,
                 detail={"funds": len(rows), "date_class": by_class,
                         "stale_snapshot_date": stale_snapshot_date,
                         "ambiguous_equal_dates": ambiguous})
    return res


def _parse_dj(payload: str) -> dict[str, tuple[float | None, float | None]]:
    doc = json.loads(payload)
    if int(doc.get("result_code", -1)) != 0:
        raise ValueError("dj result_code=%r" % doc.get("result_code"))
    items = ((doc.get("data") or {}).get("items") or [])
    out: dict[str, tuple[float | None, float | None]] = {}
    for it in items:
        d = str(it.get("date") or "")[:10]
        if not d:
            continue
        # 蛋卷同一接口有两种字段名：文档写 unit_nav/daily_growth，线上实际返回 nav/percentage
        nav = it.get("unit_nav")
        if nav in (None, ""):
            nav = it.get("nav")
        if nav in (None, ""):
            nav = it.get("value")
        growth = it.get("daily_growth")
        if growth in (None, ""):
            growth = it.get("percentage")
        try:
            out[d] = (float(nav),
                      None if growth in (None, "") else float(growth))
        except (KeyError, TypeError, ValueError):
            continue
    if not out:
        raise ValueError("dj 空数据集")
    return out


def _parse_lsjz(payload: str) -> dict[str, tuple[float | None, float | None]]:
    doc = json.loads(payload)
    data = doc.get("Data")
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = data.get("LSJZList") or []
    else:
        items = []
    out: dict[str, tuple[float | None, float | None]] = {}
    for it in items:
        d = str(it.get("FSRQ") or "")[:10]
        if not d:
            continue
        try:
            g = it.get("JZZZL")
            out[d] = (float(it["DWJZ"]), float(g) if g not in (None, "") else None)
        except (KeyError, TypeError, ValueError):
            continue
    if not out:
        raise ValueError("lsjz 空数据集")
    return out


def check_sample(conn, cfg, codes: Iterable[str], run_id: str, days: int = 250,
                 batch_id: str | None = None, business_date: str | None = None) -> dict[str, Any]:
    """抽样深检：第二源（蛋卷 -> 东财 lsjz 降级）比对最近 N 个业务日的净值与日增长率。

    A3 的三条硬规则：
      1) pair_kind 按五级独立性判定（Stage 6.1 §八）：同 vendor 是 same_source；
         不同 vendor 但无独立证据（蛋卷/腾讯 vs 东财）也只是 different_vendor_unverified，
         同样不算跨源；只有官方披露渠道或人工确认的上游独立才写 cross_source；
      2) 本批次重跑先 DELETE 本批行，不重复累计；
      3) 取不到第二源的基金写 missing_b 行，进入质量统计，不用"成功比较的交集"算 100%。
    """
    from ..fetch.http import Fetcher

    tol = _tol(cfg)
    bd = business_date or db.today_cn()
    bid = batch_id or auto_batch_id("cross_sample", bd, run_id)
    ensure_batch(conn, bid, kind="cross_sample", business_date=bd, run_id=run_id)
    fetcher = Fetcher(cfg, conn, run_id)
    now = db.now_iso()
    rows: list[dict[str, Any]] = []
    degraded = 0
    missing = 0
    used: dict[str, int] = {}
    vendors: set[str] = set()
    indep_counts: dict[str, int] = {}
    sources_arg = getattr(cfg, "sources", None)
    codes_list = list(codes)
    for code in codes_list:
        series: dict[str, tuple[float | None, float | None]] | None = None
        source_b = None
        attempts: list[str] = []
        for sid in ("dj_nav", "em_lsjz"):
            if sid not in cfg.sources:
                continue
            attempts.append(sid)
            res = fetcher.get(sid, code)
            if not res.business_ok:
                continue
            try:
                series = _parse_dj(res.text) if sid == "dj_nav" else _parse_lsjz(res.text)
            except (ValueError, json.JSONDecodeError):
                continue
            source_b = sid
            break
        if series is None:
            degraded += 1
            last_local = conn.execute(
                "SELECT nav_date FROM fund_nav_daily WHERE fcode=?"
                " ORDER BY nav_date DESC LIMIT 1", (code,)).fetchone()
            if last_local:
                attempted = attempts[-1] if attempts else "unknown"
                indep = independence_of("em_pzd", attempted, sources_arg)
                rows.append({
                    "check_id": _check_id(code, "unit_nav", last_local[0], "em_pzd",
                                          attempted, bid),
                    "business_date": last_local[0], "fcode": code,
                    "source_a": "em_pzd", "source_b": attempted,
                    "field": "unit_nav", "value_a": None, "value_b": None,
                    "delta_abs": None, "delta_rel": None, "tolerance": _tol_label(tol),
                    "status": "missing_b",
                    "detail_json": json.dumps({"attempts": attempts, "reason": "second_source_unavailable",
                                               "independence": indep, "batch_id": bid},
                                              ensure_ascii=False),
                    "checked_at": now,
                    "pair_kind": pair_kind_from_independence(indep),
                    "basis": "same_day", "date_a": last_local[0], "date_b": None,
                    "batch_id": bid, "run_id": run_id, "date_class": "missing",
                    "source_vendor_b": vendor_of(attempted)})
                missing += 1
            continue
        used[source_b] = used.get(source_b, 0) + 1
        vendors.add(vendor_of(source_b))
        indep = independence_of("em_pzd", source_b, sources_arg)
        indep_counts[indep] = indep_counts.get(indep, 0) + 1
        pk = pair_kind_from_independence(indep)
        local = conn.execute(
            "SELECT nav_date, unit_nav, growth_pct FROM fund_nav_daily WHERE fcode=?"
            " ORDER BY nav_date DESC LIMIT ?", (code, days)).fetchall()
        for r in local:
            d = r["nav_date"]
            if d not in series:
                continue
            b_nav, b_growth = series[d]
            st, delta, rel = compare(r["unit_nav"], b_nav, tol["nav_abs"], tol["nav_rel"],
                                     tol.get("nav_strict"))
            rows.append({"check_id": _check_id(code, "unit_nav", d, "em_pzd", source_b, bid),
                         "business_date": d, "fcode": code, "source_a": "em_pzd",
                         "source_b": source_b,
                         "field": "unit_nav", "value_a": r["unit_nav"], "value_b": b_nav,
                         "delta_abs": delta, "delta_rel": rel,
                         "tolerance": _tol_label(tol),
                         "status": st, "detail_json": None, "checked_at": now,
                         "pair_kind": pk, "basis": "same_day",
                         "date_a": d, "date_b": d, "batch_id": bid, "run_id": run_id,
                         "date_class": "same_day", "source_vendor_b": vendor_of(source_b)})
            if b_growth is not None and r["growth_pct"] is not None:
                st2, d2, r2 = compare(r["growth_pct"], b_growth, tol["ret_abs_pp"], tol["ret_rel"])
                rows.append({"check_id": _check_id(code, "growth_pct", d, "em_pzd", source_b, bid),
                             "business_date": d, "fcode": code, "source_a": "em_pzd",
                             "source_b": source_b,
                             "field": "growth_pct", "value_a": r["growth_pct"],
                             "value_b": b_growth,
                             "delta_abs": d2, "delta_rel": r2,
                             "tolerance": "ret_abs %.2fpp|ret_rel %.3f"
                                          % (tol["ret_abs_pp"], tol["ret_rel"]),
                             "status": st2, "detail_json": None, "checked_at": now,
                             "pair_kind": pk, "basis": "same_day",
                             "date_a": d, "date_b": d, "batch_id": bid, "run_id": run_id,
                             "date_class": "same_day",
                             "source_vendor_b": vendor_of(source_b)})
    conn.execute("DELETE FROM nav_cross_check WHERE batch_id=? AND source_a='em_pzd'", (bid,))
    written = _persist(conn, rows)
    res = {"batch_id": bid, "written": written, "rows": written, "codes": len(codes_list),
           "degraded": degraded, "missing": missing, "sources": used,
           "vendors": sorted(vendors),
           "independence": dict(sorted(indep_counts.items())),
           "mismatch": sum(1 for r in rows if r["status"] == "mismatch"),
           "soft": sum(1 for r in rows if r["status"] == "soft"),
           "pass": sum(1 for r in rows if r["status"] == "pass")}
    finish_batch(conn, bid, written, detail=res)
    return res


def check_period_returns(conn, run_id: str, cfg=None,
                         batch_id: str | None = None) -> dict[str, Any]:
    """上游阶段收益（pingzhongdata syl_1n）vs 本地链式复算的 365 天总回报。

    两个口径不完全同窗口，所以用 abs<=0.5pp OR rel<=5% 的宽容差，只用来发现量级错误。
    """
    tol = _tol(cfg)
    now = db.now_iso()
    run = conn.execute(
        "SELECT run_id, formula_contract, business_date FROM screen_run"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1").fetchone()
    if not run:
        return {"run_id": run_id, "written": 0, "funds": 0, "pass": 0, "mismatch": 0}
    screen_run_id, screen_contract = run["run_id"], run["formula_contract"]
    screen_bd = run["business_date"] or screen_run_id
    bid = batch_id or auto_batch_id("period_return", screen_bd, run_id)
    ensure_batch(conn, bid, kind="period_return", business_date=screen_bd,
                 run_id=run_id, screen_run_id=screen_run_id)
    rows = conn.execute(
        "SELECT d.fcode, p.syl_1n_pct, m.total_return_pct"
        " FROM screen_decision d"
        " JOIN src_pzd_profile p ON p.code=d.fcode"
        " JOIN fund_metric m ON m.fcode=d.fcode AND m.period_days=365"
        "   AND m.formula_contract=?"
        " WHERE d.run_id=? AND p.syl_1n_pct IS NOT NULL AND m.total_return_pct IS NOT NULL",
        (screen_contract, screen_run_id)).fetchall()
    conn.execute(
        "DELETE FROM nav_cross_check WHERE field='return_1y'"
        " AND source_a='em_pzd_syl' AND source_b='fundana_metric'")
    out = []
    for r in rows:
        st, delta, rel = compare(r["syl_1n_pct"], r["total_return_pct"],
                                 tol["ret_abs_pp"], tol["ret_rel"])
        out.append({"check_id": _check_id(r["fcode"], "return_1y", screen_run_id,
                                          "em_pzd_syl", "fundana_metric", bid),
                    "business_date": screen_bd, "fcode": r["fcode"],
                    "source_a": "em_pzd_syl", "source_b": "fundana_metric",
                    "field": "return_1y", "value_a": r["syl_1n_pct"],
                    "value_b": r["total_return_pct"],
                    "delta_abs": delta, "delta_rel": rel,
                    "tolerance": "ret_abs %.2fpp|ret_rel %.3f"
                                 % (tol["ret_abs_pp"], tol["ret_rel"]),
                    "status": st,
                    "detail_json": '{"screen_run_id": "%s", "batch_id": "%s"}'
                                   % (screen_run_id, bid),
                    "checked_at": now,
                    "pair_kind": pair_kind_of("em_pzd_syl", "fundana_metric"),
                    "basis": "period_return",
                    "date_a": None, "date_b": screen_bd, "batch_id": bid,
                    "run_id": run_id, "date_class": "period_return",
                    "source_vendor_b": vendor_of("fundana_metric")})
    written = _persist(conn, out)
    res = {"run_id": run_id, "batch_id": bid, "screen_run_id": screen_run_id,
           "written": written, "rows": written, "funds": len(rows),
           "pass": sum(1 for r in out if r["status"] == "pass"),
           "mismatch": sum(1 for r in out if r["status"] == "mismatch")}
    finish_batch(conn, bid, written, detail=res)
    return res


def period_summary(conn) -> dict[str, Any]:
    """阶段收益核对汇总（只反映当前 nav_cross_check 里的 return_1y 行）。"""
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n FROM nav_cross_check WHERE field='return_1y' GROUP BY 1").fetchall()
    total = sum(r["n"] for r in rows)
    by_status = {r["status"]: r["n"] for r in rows}
    mismatch = by_status.get("mismatch", 0)
    return {"total": total, "by_status": by_status,
            "mismatch_ratio": (mismatch / total) if total else None}


# 只有这两个状态是在"同一交易日、同一字段"上真的比过数值。
# 三档后：soft 也在同一交易日、同一字段上真的比过数值，所以进分母，但单独计数。
COMPARABLE_STATUSES = frozenset({"pass", "soft", "mismatch"})
# 日期维度的问题：不进 mismatch 分母，但必须单独披露，不能靠分母稀释掉。
DATE_BUCKETS = ("date_shift", "stale", "undetermined", "soft_lag", "date_lag")


def _latest_batch_id(conn, business_date: str, kind: str = "daily") -> str | None:
    if not _has_table(conn, "validation_batch"):
        return None
    row = conn.execute(
        "SELECT batch_id FROM validation_batch WHERE business_date=? AND kind=?"
        " ORDER BY started_at DESC, rowid DESC LIMIT 1", (business_date, kind)).fetchone()
    return row[0] if row else None


def summarize(conn, business_date: str | None = None,
              batch_id: str | None = None) -> dict[str, Any]:
    """按校验批次汇总（A1/A2/A3）。

    1) 指定 batch_id 时只看该批次；否则取该业务日最后一个 daily 批次，
       避免同日多轮把旧记录重复累计；
    2) mismatch_ratio 的分母只含同日可比行；date_shift/stale/undetermined/
       missing/soft_lag 单列，不进分母稀释；
    3) 同源对与跨源对分开统计，门禁只看跨源；
    4) date_class='legacy' 的历史行单独计数，绝不算作同日通过。
    """
    if batch_id:
        row = conn.execute("SELECT * FROM validation_batch WHERE batch_id=?",
                           (batch_id,)).fetchone()
        if row:
            business_date = row["business_date"]
    if business_date is None:
        row = conn.execute("SELECT MAX(business_date) AS d FROM nav_cross_check"
                           " WHERE field IN ('unit_nav','growth_pct')").fetchone()
        business_date = row["d"] if row else None
    if not business_date:
        return {"business_date": None, "batch_id": batch_id, "total": 0, "by_status": {},
                "by_field": {}, "by_date_class": {}, "mismatch_ratio": None,
                "comparable": 0, "mismatch": 0, "soft": 0, "soft_ratio": None,
                "degraded": True, "by_pair_kind": {}, "legacy_rows": 0, "batches": 0,
                "cross_source": {"comparable": 0, "mismatch": 0, "soft": 0,
                                 "ratio": None, "soft_ratio": None},
                "same_source": {"comparable": 0, "mismatch": 0, "soft": 0,
                                "ratio": None, "soft_ratio": None},
                "date_buckets": {b: 0 for b in DATE_BUCKETS},
                "date_issue": 0, "nav_rows": 0, "date_ratio": None,
                "by_date_class_all": {}, "stale_snapshot_date": 0,
                "ambiguous_equal_dates": 0,
                "same_day": 0, "same_day_ratio": None}
    if not batch_id:
        batch_id = _latest_batch_id(conn, business_date, "daily")
    batches = conn.execute(
        "SELECT COUNT(*) FROM validation_batch WHERE business_date=? AND kind='daily'",
        (business_date,)).fetchone()[0] if _has_table(conn, "validation_batch") else 0
    rows = conn.execute(
        "SELECT field, status, source_a, source_b, pair_kind, basis, date_class,"
        " COUNT(*) AS n FROM nav_cross_check"
        " WHERE business_date=? AND field != 'return_1y'"
        " AND ((? IS NULL AND batch_id IS NULL) OR batch_id=?)"
        " GROUP BY 1,2,3,4,5,6,7", (business_date, batch_id, batch_id)).fetchall()
    total = 0
    legacy_rows = 0
    by_status: dict[str, int] = {}
    by_field: dict[str, dict[str, int]] = {}
    by_class: dict[str, int] = {}
    by_class_all: dict[str, int] = {}
    by_pair_kind: dict[str, dict[str, int]] = {}
    buckets = {b: 0 for b in DATE_BUCKETS}
    stale_snapshot_date = 0
    ambiguous_equal_dates = 0
    if batch_id and _has_table(conn, "validation_batch"):
        brow = conn.execute("SELECT detail_json FROM validation_batch WHERE batch_id=?",
                            (batch_id,)).fetchone()
        if brow and brow[0]:
            try:
                bdet = json.loads(brow[0])
                stale_snapshot_date = int(bdet.get("stale_snapshot_date") or 0)
                ambiguous_equal_dates = int(bdet.get("ambiguous_equal_dates") or 0)
            except (TypeError, ValueError):
                pass
    comp = {"same_source": [0, 0, 0], "cross_source": [0, 0, 0]}
    for r in rows:
        n = r["n"]
        status = r["status"]
        field = r["field"]
        dc = r["date_class"]
        total += n
        by_status[status] = by_status.get(status, 0) + n
        by_field.setdefault(field, {})[status] = by_field.setdefault(field, {}).get(status, 0) + n
        # 日期分类只按 unit_nav 行统计：nav_date 伴随行是同一只基金的派生记录，
        # 混进来会把 date_issue 重复计一遍（旧版 3,246 vs 3,217 的差就是这个）。
        if dc:
            by_class_all[dc] = by_class_all.get(dc, 0) + n
        if field == "unit_nav" and dc:
            by_class[dc] = by_class.get(dc, 0) + n
        if dc == "legacy":
            if field == "unit_nav":
                legacy_rows += n
            continue
        pk = r["pair_kind"] or pair_kind_of(r["source_a"], r["source_b"])
        by_pair_kind.setdefault(pk, {})[status] = by_pair_kind.setdefault(pk, {}).get(status, 0) + n
        basis = r["basis"] or ("same_day" if (field != "nav_date"
                                              and status in COMPARABLE_STATUSES) else "")
        same_day_basis = (dc == "same_day") if dc else (basis == "same_day")
        if field != "nav_date" and same_day_basis and status in COMPARABLE_STATUSES:
            comp.setdefault(pk, [0, 0, 0])
            comp[pk][0] += n
            if status == "mismatch":
                comp[pk][1] += n
            elif status == "soft":
                comp[pk][2] += n
        if status in DATE_BUCKETS:
            buckets[status] = buckets.get(status, 0) + n
    comparable = sum(v[0] for v in comp.values())
    mismatch = sum(v[1] for v in comp.values())
    soft = sum(v[2] for v in comp.values())
    cross_comp, cross_mis, cross_soft = comp.get("cross_source", [0, 0, 0])
    same_comp, same_mis, same_soft = comp.get("same_source", [0, 0, 0])
    date_field = by_field.get("nav_date") or {}
    same_day = int(date_field.get("pass", 0))
    funds = sum(date_field.values())
    nav_total = sum((by_field.get("unit_nav") or {}).values())
    date_issue = sum(by_class.get(c, 0) for c in
                     ("date_shift_confirmed", "date_shift_suspected", "stale", "undetermined"))
    return {"business_date": business_date, "batch_id": batch_id, "total": total,
            "by_status": by_status, "by_field": by_field, "by_date_class": by_class,
            "by_pair_kind": by_pair_kind, "legacy_rows": legacy_rows, "batches": batches,
            "mismatch_ratio": (mismatch / comparable) if comparable else None,
            "mismatch_ratio_all": (by_status.get("mismatch", 0) / total) if total else None,
            "comparable": comparable, "mismatch": mismatch, "soft": soft,
            "soft_ratio": (soft / comparable) if comparable else None,
            "cross_source": {"comparable": cross_comp, "mismatch": cross_mis, "soft": cross_soft,
                             "ratio": (cross_mis / cross_comp) if cross_comp else None,
                             "soft_ratio": (cross_soft / cross_comp) if cross_comp else None},
            "same_source": {"comparable": same_comp, "mismatch": same_mis, "soft": same_soft,
                            "ratio": (same_mis / same_comp) if same_comp else None,
                            "soft_ratio": (same_soft / same_comp) if same_comp else None},
            "date_buckets": buckets,
            "date_issue": date_issue, "nav_rows": nav_total,
            "date_ratio": (date_issue / nav_total) if nav_total else None,
            # 分项比率：date_ratio 把 confirmed/suspected/stale/undetermined 四类都算进
            # 异常分子，单看一个数字会让人误以为全是"已确认错位"。分项给出后，
            # 报告必须同时写明构成，不得只引用 date_ratio。
            "date_class_ratio": {c: (by_class.get(c, 0) / nav_total) if nav_total else None
                                 for c in ("date_shift_confirmed", "date_shift_suspected",
                                           "stale", "undetermined")},
            "by_date_class_all": by_class_all,
            "stale_snapshot_date": stale_snapshot_date,
            "ambiguous_equal_dates": ambiguous_equal_dates,
            "same_day": same_day,
            "same_day_ratio": (same_day / funds) if funds else None,
            "degraded": total == 0}


def cross_source_summary(conn, since: str | None = None, days: int = 7,
                         batch_id: str | None = None) -> dict[str, Any]:
    """跨源抽样汇总（跨供应商，不含同源对）。

    A3：按每个业务日**最后一个** cross_sample 批次聚合，同日多轮不重复累计；
    legacy（batch_id 为空或 date_class=legacy）一律不进分子分母。
    传入 batch_id 时只看该批次（门禁用：只认本轮抽样）。
    """
    params: list[Any] = []
    clause = (" AND field IN ('unit_nav','growth_pct')"
              " AND COALESCE(date_class,'') <> 'legacy'")
    if batch_id:
        clause += " AND batch_id = ?"
        params.append(batch_id)
    elif since:
        try:
            start = (date.fromisoformat(since[:10]) - timedelta(days=days)).isoformat()
        except ValueError:
            start = since[:10]
        clause += " AND business_date >= ?"
        params.append(start)
    if not batch_id:
        clause += (" AND (batch_id IS NULL OR batch_id = (SELECT b.batch_id FROM validation_batch b"
                   "   WHERE b.business_date=c.business_date AND b.kind='cross_sample'"
                   "   ORDER BY b.started_at DESC, b.rowid DESC LIMIT 1))")
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n, COUNT(DISTINCT business_date) AS d,"
        " MIN(business_date) AS d0, MAX(business_date) AS d1,"
        " GROUP_CONCAT(DISTINCT source_b) AS srcs"
        " FROM nav_cross_check c WHERE pair_kind='cross_source'" + clause
        + " GROUP BY 1", params).fetchall()
    comparable = mismatch = soft = dates = 0
    srcs: set[str] = set()
    for r in rows:
        n = r["n"]
        if r["status"] in COMPARABLE_STATUSES:
            comparable += n
            if r["status"] == "mismatch":
                mismatch += n
            elif r["status"] == "soft":
                soft += n
        dates = max(dates, int(r["d"] or 0))
        for s in (r["srcs"] or "").split(","):
            if s:
                srcs.add(s)
    return {"comparable": comparable, "mismatch": mismatch, "soft": soft,
            "ratio": (mismatch / comparable) if comparable else None,
            "soft_ratio": (soft / comparable) if comparable else None,
            "dates": dates, "sources": sorted(srcs), "since": since,
            "batch_id": batch_id}


def independence_coverage(conn, *, days: int = 7, since: str | None = None) -> dict[str, Any]:
    """近 N 天跨源抽样样本的独立性分布（健康页展示，不改门禁）。

    §八 要求健康页同时回答两件事：
      1) 有没有**不同供应商**的样本（DIFFERENT_VENDOR_UNVERIFIED 及以上）；
      2) 有没有**已确认独立**的样本（INDEPENDENT_CHANNEL / VERIFIED_INDEPENDENT_UPSTREAM）。

    两个数字分开报，避免把"换了域名/换了封装"当成独立证据。计数来自
    validation_batch.detail_json 里 check_sample 落盘的 independence 分布，
    只取每个业务日**最后一个** cross_sample 批次（同日多轮不重复累计）。
    """
    if not _has_table(conn, "validation_batch"):
        return {"batches": 0, "by_level": {}, "verified": 0, "unverified": 0,
                "different_vendor": 0, "independent_comparable": 0,
                "independent_mismatch": 0, "detail": "无 validation_batch 表"}
    clause = "kind='cross_sample' AND status='completed'"
    params: list[Any] = []
    if since:
        try:
            start = (date.fromisoformat(since[:10]) - timedelta(days=days)).isoformat()
        except ValueError:
            start = since[:10]
        clause += " AND business_date >= ?"
        params.append(start)
    rows = conn.execute(
        "SELECT batch_id, business_date, detail_json FROM validation_batch"
        " WHERE " + clause + " ORDER BY business_date DESC, started_at DESC, rowid DESC",
        params).fetchall()
    seen: set[str] = set()
    by_level: dict[str, int] = {}
    batches = 0
    for r in rows:
        bd = r["business_date"] or ""
        if bd in seen:
            continue
        seen.add(bd)
        if len(seen) > days:
            break
        try:
            detail = json.loads(r["detail_json"] or "{}")
        except (ValueError, TypeError):
            continue
        levels = detail.get("independence") or {}
        if not isinstance(levels, dict) or not levels:
            continue
        batches += 1
        for k, v in levels.items():
            try:
                by_level[k] = by_level.get(k, 0) + int(v)
            except (TypeError, ValueError):
                continue
    verified = sum(v for k, v in by_level.items() if INDEPENDENCE_RANK.get(k, 0) >= CROSS_SOURCE_MIN_RANK)
    total = sum(by_level.values())
    different_vendor = sum(v for k, v in by_level.items()
                           if INDEPENDENCE_RANK.get(k, 0) >= INDEPENDENCE_RANK[DIFFERENT_VENDOR_UNVERIFIED])
    ind = cross_source_summary(conn, since=since, days=days)
    return {"batches": batches, "by_level": dict(sorted(by_level.items())),
            "verified": verified, "unverified": total - verified,
            "different_vendor": different_vendor,
            "independent_comparable": int(ind.get("comparable") or 0),
            "independent_mismatch": int(ind.get("mismatch") or 0),
            "detail": ("近 %d 天 %d 个抽样批次：不同供应商 %d 条，其中已确认独立 %d 条"
                       % (days, batches, different_vendor, verified))}


def coverage_alarm(conn, cfg=None, *, days: int = 7, since: str | None = None,
                   min_comparable: int = 20) -> dict[str, Any]:
    """跨源独立校验的持续覆盖告警（F-20）。

    require_cross_source 现在是 false，门禁只 warn 不 block —— 这没问题，但它
    意味着"跨源校验长期没样本"可以和"跨源校验通过"长得一模一样。这里单独
    回答一个问题：最近 N 天里，到底有没有真正的跨供应商样本？

    返回 status：ok / warn（无样本或少样本）/ unknown（无表）。
    """
    try:
        summary = cross_source_summary(conn, since=since, days=days)
    except Exception as exc:                            # noqa: BLE001 - 旧库缺列
        return {"status": "unknown", "detail": "跨源汇总不可用：%s" % exc, "days": days}
    comparable = int(summary.get("comparable") or 0)
    dates = int(summary.get("dates") or 0)
    require = True
    if cfg is not None:
        try:
            require = bool(cfg.get("gate", "require_cross_source", default=False))
        except Exception:                               # noqa: BLE001 - 无配置桩
            require = False
    if comparable >= min_comparable and dates >= 1:
        status = "ok"
        detail = ("近 %d 天跨源可比 %d 条（%d 个业务日），不一致率 %s"
                  % (days, comparable, dates,
                     "%.2f%%" % (100.0 * summary["ratio"]) if summary.get("ratio") is not None else "-"))
    else:
        status = "warn"
        detail = ("近 %d 天跨源可比仅 %d 条（%d 个业务日），独立校验处于停摆状态%s"
                  % (days, comparable, dates,
                     "；门禁 require_cross_source=true 时会因此阻断" if require
                     else "；当前 require_cross_source=false，只在健康页告警"))
    try:
        indep = independence_coverage(conn, days=days, since=since)
    except Exception as exc:                            # noqa: BLE001 - 旧库缺表
        indep = {"batches": 0, "by_level": {}, "verified": 0, "unverified": 0,
                 "different_vendor": 0, "independent_comparable": 0,
                 "independent_mismatch": 0, "detail": "独立性统计不可用：%s" % exc}
    if comparable == 0 and indep.get("verified"):
        # 有已确认独立样本、却没有可比的 cross_source 行：说明口径或落库不一致，单独提示。
        detail += "；已确认独立样本 %d 条但无可比行（需检查 pair_kind 落库）" % indep["verified"]
    elif comparable == 0:
        detail += "；%s" % (indep.get("detail") or "无独立性样本")
    return dict(summary, status=status, detail=detail, days=days,
                min_comparable=min_comparable, require_cross_source=require,
                independence=indep)


def _days_between(a: str, b: str) -> int:
    return abs((date.fromisoformat(a[:10]) - date.fromisoformat(b[:10])).days)
