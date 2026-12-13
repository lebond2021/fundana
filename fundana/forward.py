"""前瞻验证（§15 / ADR-048）：冻结每轮正式榜，用**之后的**净值检验它。

三条纪律（缺一不可，否则前瞻就是自证）：
1. 只取 nav_date > cohort.business_date 的净值 —— 绝不用建仓日之前的数据（防未来函数）；
2. 样本不足一律 not_ready，**绝不写 0 收益**；净值断流（清盘/停牌）记 unverifiable 且不剔除，
   因为"消失的基金"本身就是结论的一部分；
3. 证据等级按"有多少独立决策月份的成熟 cohort"决定，不允许用同一批数据重复计数升级。

对照组分两类：
- control_style：同风格、基础门禁通过但未入选 —— 回答"选出来的比没选的好吗"；
- control_risk：同风格里冻结时点风险最接近的 3 只 —— 回答"同样的风险预算下更好吗"。
"""
from __future__ import annotations

import hashlib
import json
import statistics
import uuid
from datetime import date, timedelta
from typing import Any

from . import db

FORMAL_BOARDS = ("bond_stable", "bond_enhanced")
NON_FORMAL_LAYERS = ("L6C", "L7", "L8")


def _f(cfg, key: str, default):
    # F-115: dict.get 的关键字 default 只对配置对象成立，纯 dict 会抛
    # TypeError: dict.get() takes no keyword arguments。统一走位置参数。
    v = (cfg.get("forward", {}) or {}) if cfg is not None else {}
    return v.get(key, default)


def _cols(conn, table: str) -> set:
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(%s)" % table)}
    except Exception:                                        # noqa: BLE001
        return set()


def _revision_filter(conn) -> str:
    """F-69：同日修订产生的 cohort 不是新的独立预测样本（D-71）。"""
    return "" if "is_revision" not in _cols(conn, "forward_cohort") else \
        " AND COALESCE(is_revision, 0) = 0"


# ── Stage 6.14 §8：前瞻观察的 append-only 修订留痕（F-86） ──────────────────
# 背景：forward_observation 一直是原地 UPDATE（生产 201,192 行），一条 matured
# 什么时候算出来、基于哪一版输入、有没有被重算过，事后无从回答。这里只加留痕，
# 判定口径（horizon 30/90/180/365、matured / not_ready / unverifiable）一行不动。
REVISION_TABLE = "forward_observation_revision"

# 观察载荷：status + 结果数值 + 依据字段。整份载荷进 prev_value / new_value（JSON），
# 所以修订行自带"当时是按什么算的"，不必回头去猜。
OBSERVATION_FIELDS = ("status", "start_date", "end_date", "n_obs", "max_gap_days",
                      "start_lag_days", "total_return_pct", "annual_dec", "mdd_dec",
                      "reason_code", "input_hash")

# 计算输入指纹的口径版本：收益路径、窗口规则、门槛任一改变都要进位，
# 否则"同 hash"会被误读成"同输入"（F-109）。
FORWARD_CONTRACT = "forward-observe-2026.12.1"

# 什么算"结论变了"：状态 + 结果数值。依据字段（n_obs / end_date / reason_code…）
# 会随净值到账每天变化，但它们不改变结论；若一并算作变更，not_ready 行会每天刷一条
# 修订，留痕立刻被噪声淹没。§8 要回答的是"结论何时变、基于哪版输入"。
JUDGMENT_FIELDS = ("status", "total_return_pct", "annual_dec", "mdd_dec")


def observation_id(cohort_id: str, fcode: str, horizon_days: int) -> str:
    """观察行的稳定业务主键。

    forward_observation 的主键是 (cohort_id, fcode, horizon_days) 三元组，没有单列 id；
    修订台账用它的字符串形式做外键，避免为了留痕去改主键。
    """
    return "%s|%s|%d" % (cohort_id, fcode, int(horizon_days))


def _split_observation_id(value) -> tuple[str, str, int] | None:
    parts = str(value or "").rsplit("|", 2)
    if len(parts) != 3:
        return None
    try:
        return parts[0], parts[1], int(parts[2])
    except ValueError:
        return None


def _tables(conn) -> set:
    try:
        return {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    except Exception:                                        # noqa: BLE001
        return set()


def _canonical(payload) -> dict:
    """载荷规范化：固定字段顺序、缺字段补 None、浮点按 1e-10 归一。

    浮点归一很重要：同一次计算重跑两次，链式复利的末位可能差 1e-16，
    不归一就会把"同值重算"误判成变更、凭空产生修订。
    """
    if not isinstance(payload, dict):
        try:
            payload = dict(payload)
        except Exception:                                    # noqa: BLE001
            payload = {}
    out: dict[str, Any] = {}
    for k in OBSERVATION_FIELDS:
        v = payload.get(k)
        if isinstance(v, bool):
            v = int(v)
        elif isinstance(v, float):
            v = round(v, 10)
        out[k] = v
    return out


def _judgment(canon: dict) -> tuple:
    return tuple(canon.get(k) for k in JUDGMENT_FIELDS)


def _row_get(row, key: str, default=None):
    if row is None:
        return default
    try:
        return row[key]
    except (IndexError, KeyError):
        return default


def _member_roles(conn, cohort_id: str) -> dict[str, set]:
    """(cohort, fcode) -> 角色集合。同一基金可以同时是 formal 与对照（或多条 matched_to），
    但经济观察只有一条 —— 汇总必须按观察聚合，不能按 member 行聚合（F-105/F-106）。"""
    out: dict[str, set] = {}
    for r in conn.execute(
            "SELECT fcode, role FROM forward_member WHERE cohort_id=?", (cohort_id,)):
        out.setdefault(r["fcode"], set()).add(r["role"])
    return out


def _obs_row(conn, key):
    try:
        return conn.execute(
            "SELECT * FROM forward_observation"
            " WHERE cohort_id=? AND fcode=? AND horizon_days=?", key).fetchone()
    except Exception:                                        # noqa: BLE001
        return None


def _write_observation(conn, key, payload: dict, cols: set, *, revision_no: int,
                       computed_at: str | None, touch: str, exists: bool) -> None:
    """落当前值。列按库内实况取（旧库可能没有 revision_no / last_computed_at）。

    - 值变了（或首写）才写 computed_at —— 它表示"当前值产生的时刻"；
    - last_computed_at 每次求值都刷新 —— 它表示"最后一次被重算过"。
    两条合起来才能回答"这条 matured 是不是被重算过、重算有没有改变结论"。
    """
    data: list[tuple[str, Any]] = [(k, payload.get(k)) for k in OBSERVATION_FIELDS if k in cols]
    if "revision_no" in cols:
        data.append(("revision_no", revision_no))
    if "last_computed_at" in cols:
        data.append(("last_computed_at", touch))
    if "last_attempted_at" in cols:
        data.append(("last_attempted_at", touch))
    if computed_at is not None and "last_value_changed_at" in cols:
        data.append(("last_value_changed_at", computed_at))
    if exists:
        if computed_at is not None and "computed_at" in cols:
            data.append(("computed_at", computed_at))
        if not data:
            return
        sets = ", ".join("%s=?" % k for k, _ in data)
        conn.execute("UPDATE forward_observation SET %s"
                     " WHERE cohort_id=? AND fcode=? AND horizon_days=?" % sets,
                     tuple(v for _, v in data) + tuple(key))
        return
    data.extend([("cohort_id", key[0]), ("fcode", key[1]), ("horizon_days", key[2])])
    if "computed_at" in cols:
        data.append(("computed_at", computed_at or touch))
    names = ", ".join(k for k, _ in data)
    marks = ", ".join("?" * len(data))
    conn.execute("INSERT INTO forward_observation(%s) VALUES(%s)" % (names, marks),
                 tuple(v for _, v in data))


def record_revision(conn, observation_id, *, prev, new, inputs_version, reason,
                    publication_id=None, computed_at=None) -> dict[str, Any]:
    """前瞻观察的**唯一**写入口：先落当前值，再（仅当结论变化时）追加一条修订。

    prev 传 None = 由本函数按 observation_id 回读现有行（推荐，调用方不必自己维护前值）；
    也可显式传上一版载荷用于回放/补录。new 是本次算出的载荷（_observe 的返回值）。

    规则：
    - 只有 JUDGMENT_FIELDS 真的变化才写 revision；同值重算只刷新 last_computed_at；
    - 首写（库内无该行）写一条 is_initial=1 的修订，prev_* 为 NULL —— 这样"第一版结论
      基于哪版输入算出来"同样有答案，留痕不留空白；
    - revision_no 自增，且恒等于该 observation 在台账里的条数（首写 = 1）；
    - same_day_revision_of 指向同一 observation **当天**上一条 revision_id（本地日期）。

    事务由调用方控制（与 create_cohort / evaluate 一致）：本函数不 commit。
    """
    oid = str(observation_id)
    key = _split_observation_id(oid)
    stamp = str(computed_at or db.now_iso())
    cols = _cols(conn, "forward_observation")
    row = _obs_row(conn, key) if key is not None else None

    if prev is not None:
        prev_payload = prev
    elif row is not None:
        prev_payload = {k: _row_get(row, k) for k in OBSERVATION_FIELDS}
    else:
        prev_payload = None

    prev_canon = _canonical(prev_payload) if prev_payload is not None else None
    new_canon = _canonical(new)
    if new_canon.get("status") is None:
        raise ValueError("record_revision: new 载荷必须带 status")

    initial = prev_canon is None
    changed = initial or _judgment(prev_canon) != _judgment(new_canon)

    cur_no = 0
    try:
        cur_no = int(_row_get(row, "revision_no") or 0)
    except (TypeError, ValueError):
        cur_no = 0
    rev_no = cur_no + 1 if changed else cur_no

    if key is not None:
        _write_observation(conn, key, new_canon, cols, revision_no=rev_no,
                           computed_at=stamp if changed else None, touch=stamp,
                           exists=row is not None)

    out = {"observation_id": oid, "changed": changed, "initial": initial,
           "recorded": False, "revision_id": None, "revision_no": rev_no,
           "same_day_revision_of": None, "computed_at": stamp,
           "reason": reason, "inputs_version": inputs_version,
           "trail_table": REVISION_TABLE in _tables(conn)}
    if not changed or not out["trail_table"]:
        return out

    same_day = None
    prev_rev = conn.execute(
        "SELECT revision_id FROM %s WHERE observation_id=?"
        " AND substr(computed_at, 1, 10) = ? AND revision_no < ?"
        " ORDER BY revision_no DESC, rowid DESC LIMIT 1" % REVISION_TABLE,
        (oid, stamp[:10], rev_no)).fetchone()
    if prev_rev is not None:
        same_day = prev_rev[0]

    revision_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO %s(revision_id, observation_id, cohort_id, fcode, horizon_days,"
        " revision_no, is_initial, prev_status, new_status, prev_value, new_value,"
        " prev_return_pct, new_return_pct, inputs_version, computed_at, reason,"
        " publication_id, same_day_revision_of)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)" % REVISION_TABLE,
        (revision_id, oid, key[0] if key else None, key[1] if key else None,
         key[2] if key else None, rev_no, 1 if initial else 0,
         prev_canon.get("status") if prev_canon else None, new_canon.get("status"),
         json.dumps(prev_canon, ensure_ascii=False, sort_keys=True) if prev_canon else None,
         json.dumps(new_canon, ensure_ascii=False, sort_keys=True),
         prev_canon.get("total_return_pct") if prev_canon else None,
         new_canon.get("total_return_pct"), inputs_version, stamp, reason,
         publication_id, same_day))
    out.update({"recorded": True, "revision_id": revision_id,
                "same_day_revision_of": same_day})
    return out


def create_cohort(conn, cfg, run_id: str, business_date: str | None = None,
                  publication_id: str | None = None, source: str = "live") -> dict[str, Any]:
    run = conn.execute("SELECT * FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
    if run is None:
        raise ValueError("run_id 不存在: %s" % run_id)
    business_date = business_date or (run["business_date"] or "")
    if not business_date:
        business_date = conn.execute(
            "SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()[0] or db.today_cn()

    picks = conn.execute(
        "SELECT p.fcode, p.board, p.formal_score, d.style_code"
        " FROM screen_pick p LEFT JOIN screen_decision d"
        "   ON d.run_id = p.run_id AND d.fcode = p.fcode"
        " WHERE p.run_id = ? AND p.board IN (?,?)", (run_id,) + FORMAL_BOARDS).fetchall()
    formal = [dict(r) for r in picks]
    formal_codes = {r["fcode"] for r in formal}

    ctrl = conn.execute(
        "SELECT d.fcode, d.style_code FROM screen_decision d"
        " WHERE d.run_id = ? AND d.passed = 0 AND d.layer_reached IN (?,?,?)",
        (run_id,) + NON_FORMAL_LAYERS).fetchall()
    ctrl = [dict(r) for r in ctrl if r["fcode"] not in formal_codes]

    # 冻结时点的风险画像：只用 cohort 之前已存在的指标行，绝不看未来
    contract = run["formula_contract"]
    risk: dict[str, tuple[float | None, float | None]] = {}
    for m in conn.execute("SELECT fcode, vol_dec, mdd_dec FROM fund_metric"
                          " WHERE period_days = 365 AND formula_contract = ?", (contract,)):
        risk[m["fcode"]] = (m["vol_dec"], m["mdd_dec"])

    neighbors = int(_f(cfg, "control_risk_neighbors", 3))
    by_style: dict[str, list[dict]] = {}
    for r in ctrl:
        by_style.setdefault(r["style_code"] or "bond_pure", []).append(r)

    members: list[dict[str, Any]] = []
    for r in formal:
        members.append({"cohort_id": run_id, "fcode": r["fcode"], "role": "formal",
                        "matched_to": "", "style_code": r["style_code"],
                        "formal_score": r["formal_score"]})
        style = r["style_code"] or "bond_pure"
        pool = by_style.get(style) or []
        if not pool:
            continue
        fv, fm = risk.get(r["fcode"], (None, None))
        scored = []
        for p in pool:
            pv, pm = risk.get(p["fcode"], (None, None))
            if None in (fv, fm, pv, pm):
                dist = 1e6
            else:
                dist = abs(pv - fv) / 0.01 + abs(pm - fm) / 0.01
            scored.append((dist, p["fcode"]))
        scored.sort()
        for _dist, code in scored[:neighbors]:
            members.append({"cohort_id": run_id, "fcode": code, "role": "control_risk",
                            "matched_to": r["fcode"], "style_code": style,
                            "formal_score": None})

    seen: set[tuple] = set()
    for r in ctrl:
        key = (r["fcode"], "control_style")
        if key in seen:
            continue
        seen.add(key)
        members.append({"cohort_id": run_id, "fcode": r["fcode"], "role": "control_style",
                        "matched_to": "", "style_code": r["style_code"],
                        "formal_score": None})

    # D-71：同一 business_date 已有非修订 cohort -> 本轮是同日修订，标 is_revision=1，
    # revision_of 指向首个 cohort。修订 cohort 仍保留（可追溯），但不计入独立样本。
    is_revision, revision_of = 0, None
    has_rev = "is_revision" in _cols(conn, "forward_cohort")
    if has_rev:
        prev = conn.execute(
            "SELECT cohort_id FROM forward_cohort WHERE business_date = ?"
            " AND COALESCE(is_revision, 0) = 0 ORDER BY created_at, rowid LIMIT 1",
            (business_date,)).fetchone()
        if prev is not None and prev[0] != run_id:
            is_revision, revision_of = 1, prev[0]

    freeze = {"formula_contract": contract, "risk_free_rate": (cfg.get("risk", default={}) or {}).get("risk_free_rate"),
              "config_hash": run["config_hash"], "code_version": run["code_version"],
              "formal": len(formal), "control_style": sum(1 for m in members if m["role"] == "control_style"),
              "control_risk": sum(1 for m in members if m["role"] == "control_risk"),
              "frozen_at": db.now_iso(), "source": source,
              "is_revision": is_revision, "revision_of": revision_of}

    if has_rev:
        conn.execute(
            "INSERT OR REPLACE INTO forward_cohort(cohort_id, run_id, publication_id, business_date,"
            " source, strategy_version, formula_contract, universe_count, investable_count,"
            " freeze_json, created_at, is_revision, revision_of)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, run_id, publication_id, business_date, source,
             str(run["profile"]), contract, int(run["universe_count"] or 0),
             int(run["base_pass_count"] or 0), json.dumps(freeze, ensure_ascii=False),
             freeze["frozen_at"], is_revision, revision_of))
    else:
        conn.execute(
            "INSERT OR REPLACE INTO forward_cohort(cohort_id, run_id, publication_id, business_date,"
            " source, strategy_version, formula_contract, universe_count, investable_count,"
            " freeze_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, run_id, publication_id, business_date, source,
             str(run["profile"]), contract, int(run["universe_count"] or 0),
             int(run["base_pass_count"] or 0), json.dumps(freeze, ensure_ascii=False), freeze["frozen_at"]))
    conn.executemany(
        "INSERT OR REPLACE INTO forward_member(cohort_id, fcode, role, matched_to, style_code,"
        " formal_score) VALUES(:cohort_id, :fcode, :role, :matched_to, :style_code, :formal_score)",
        members)
    conn.commit()
    return {"cohort_id": run_id, "business_date": business_date, "members": len(members),
            "formal": len(formal), "control_style": freeze["control_style"],
            "control_risk": freeze["control_risk"], "source": source,
            "is_revision": is_revision, "revision_of": revision_of}


def _series(conn, fcode: str, start: str, end: str) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT nav_date, unit_nav, growth_pct FROM fund_nav_daily"
        " WHERE fcode = ? AND nav_date > ? AND nav_date <= ? ORDER BY nav_date",
        (fcode, start, end))]


def _chain(rows: list[dict]) -> tuple[float | None, float | None, int]:
    """返回 (total_return_pct, mdd_dec, max_gap_days)。优先日增长率链式复利。"""
    wealth = 1.0
    peak = 1.0
    mdd = 0.0
    prev_nav = None
    prev_date = None
    max_gap = 0
    used = 0
    for r in rows:
        g = r["growth_pct"]
        if g is None and prev_nav and r["unit_nav"]:
            g = (r["unit_nav"] / prev_nav - 1.0) * 100.0
        if g is not None:
            wealth *= 1.0 + float(g) / 100.0
            peak = max(peak, wealth)
            if peak > 0:
                mdd = max(mdd, 1.0 - wealth / peak)
            used += 1
        if r["unit_nav"]:
            prev_nav = float(r["unit_nav"])
        if prev_date:
            max_gap = max(max_gap, (date.fromisoformat(r["nav_date"]) - date.fromisoformat(prev_date)).days)
        prev_date = r["nav_date"]
    if used == 0:
        return None, None, max_gap
    return (wealth - 1.0) * 100.0, mdd, max_gap


def _input_hash(cohort: dict, fcode: str, horizon: int, rows: list[dict],
                version: str | None, min_ratio: float) -> str:
    """观察的实际输入指纹：起算日、期限、用到的净值行、门槛、输入版本、口径版本。

    没有它，两轮 evaluate 之间"值变了"无法回答是输入变了还是逻辑变了（F-109）。
    """
    payload = {
        "contract": FORWARD_CONTRACT,
        "business_date": str(cohort.get("business_date") or "")[:10],
        "fcode": fcode,
        "horizon_days": int(horizon),
        "min_ratio": min_ratio,
        "inputs_version": version,
        "rows": [[str(r.get("nav_date") or "")[:10], r.get("unit_nav"), r.get("acc_nav")]
                 for r in rows],
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     default=str).encode("utf-8")).hexdigest()


def _observe(conn, cohort: dict, fcode: str, horizon: int, min_ratio: float,
             grace_days: int, rows: list[dict] | None = None,
             today: str | None = None) -> dict[str, Any]:
    start = cohort["business_date"][:10]
    try:
        target = (date.fromisoformat(start) + timedelta(days=horizon)).isoformat()
    except ValueError:
        return {"status": "not_ready", "reason_code": "bad_business_date"}
    today = today or db.today_cn()
    if rows is None:
        rows = _series(conn, fcode, start, target)
    if not rows:
        return {"status": "not_ready", "reason_code": "no_nav_after_cohort"}
    end = rows[-1]["nav_date"]
    lag = (date.fromisoformat(target) - date.fromisoformat(end)).days
    total, mdd, max_gap = _chain(rows)
    expected = max(3, int(round(horizon * 252.0 / 365.0 * min_ratio)))
    base = {"start_date": rows[0]["nav_date"], "end_date": end, "n_obs": len(rows),
            "max_gap_days": max_gap, "start_lag_days":
                (date.fromisoformat(rows[0]["nav_date"]) - date.fromisoformat(start)).days,
            "total_return_pct": total, "mdd_dec": mdd}
    if target > today:
        base.update({"status": "not_ready", "reason_code": "horizon_not_elapsed",
                     "total_return_pct": None, "mdd_dec": None})
        return base
    if lag > grace_days:
        base.update({"status": "unverifiable", "reason_code": "nav_stopped_%dd" % lag,
                     "total_return_pct": None, "mdd_dec": None})
        return base
    if len(rows) < expected:
        base.update({"status": "not_ready", "reason_code": "insufficient_points_%d<%d" % (len(rows), expected),
                     "total_return_pct": None, "mdd_dec": None})
        return base
    years = horizon / 365.25
    annual = None
    if total is not None and years > 0:
        annual = (1.0 + total / 100.0) ** (1.0 / years) - 1.0
    base.update({"status": "matured", "reason_code": None, "annual_dec": annual})
    return base


def evaluate(conn, cfg, cohort_id: str | None = None, *, due_only: bool = False,
             today: str | None = None, inputs_version: str | None = None,
             reason: str | None = None) -> dict[str, Any]:
    """评估 cohort。

    `due_only=True` 是日常路径：只处理**已经到期**的 horizon，并跳过已 matured 的行。
    历史缺陷（F-67）：daily 只评估"刚建立的 cohort"，而刚建立的 cohort 必然拿不到
    business_date 之后的净值，于是全部停留在 not_ready/no_nav_after_cohort，永不成熟。

    §8 留痕：所有写入都走 record_revision。`inputs_version` 记"这次用的是哪一版输入"
    （缺省取 cohort 自己的 publication_id，再退 run_id），`reason` 记触发原因
    （缺省按路径取 cohort_freeze / due_only_refresh）。判定口径不变，只加留痕。
    """
    horizons = [int(h) for h in _f(cfg, "horizons_days", [30, 90, 180, 365])]
    min_ratio = float(_f(cfg, "min_points_ratio", 0.8))
    grace = int(_f(cfg, "grace_days", 10))
    today_s = today or db.today_cn()
    today_d = date.fromisoformat(today_s)
    if cohort_id:
        cohorts = [dict(r) for r in conn.execute("SELECT * FROM forward_cohort WHERE cohort_id=?",
                                                 (cohort_id,))]
    else:
        cohorts = [dict(r) for r in conn.execute("SELECT * FROM forward_cohort ORDER BY created_at")]
    counts = {"matured": 0, "not_ready": 0, "unverifiable": 0}
    skipped = {"horizon_not_due": 0, "already_matured": 0, "bad_cohort_date": 0}
    revisions = unchanged = trail_missing = 0
    for co in cohorts:
        try:
            base_d = date.fromisoformat(str(co["business_date"])[:10])
        except (TypeError, ValueError):
            skipped["bad_cohort_date"] += 1
            continue
        targets = {h: base_d + timedelta(days=h) for h in horizons}
        due = [h for h in horizons if (targets[h] <= today_d)] if due_only else list(horizons)
        skipped["horizon_not_due"] += len(horizons) - len(due)
        if not due:
            continue
        # F-106：member 行按 (cohort,fcode,role,matched_to) 存，同一基金可能多行。
        # 经济观察的键是 (cohort, fcode, horizon)，所以先按 fcode 收敛，避免同一观察
        # 被重算 N 次（最高重数 39）、counts 被放大、_series 被重复查 N 次。
        members: list[dict] = []
        _seen: dict[str, dict] = {}
        for r in conn.execute(
                "SELECT fcode, role FROM forward_member WHERE cohort_id=?", (co["cohort_id"],)):
            m = _seen.get(r["fcode"])
            if m is None:
                m = _seen[r["fcode"]] = {"fcode": r["fcode"], "role": r["role"], "roles": []}
                members.append(m)
            if r["role"] not in m["roles"]:
                m["roles"].append(r["role"])
        done: set[tuple] = set()
        if due_only:
            done = {(r["fcode"], int(r["horizon_days"])) for r in conn.execute(
                "SELECT fcode, horizon_days FROM forward_observation"
                " WHERE cohort_id=? AND status='matured'", (co["cohort_id"],))}
        max_target = max(targets[h] for h in due).isoformat()
        # 一次 cohort 求值共用一个时间戳：同一轮算出来的行，computed_at 应当相同，
        # 否则同一批次的行会散落在不同秒上，审计时反而看不出"这一轮"。
        stamp = db.now_iso()
        version = inputs_version or co.get("publication_id") or co.get("run_id")
        why = reason or ("due_only_refresh" if due_only else "cohort_freeze")
        for m in members:
            series = _series(conn, m["fcode"], str(co["business_date"])[:10], max_target)
            for h in due:
                if (m["fcode"], h) in done:
                    skipped["already_matured"] += 1
                    continue
                tgt = targets[h].isoformat()
                rows = [r for r in series if r["nav_date"] <= tgt]
                obs = _observe(conn, co, m["fcode"], h, min_ratio, grace, rows=rows, today=today_s)
                obs["input_hash"] = _input_hash(co, m["fcode"], h, rows, version, min_ratio)
                counts[obs["status"]] = counts.get(obs["status"], 0) + 1
                trail = record_revision(
                    conn, observation_id(co["cohort_id"], m["fcode"], h), prev=None, new=obs,
                    inputs_version=version, reason=why,
                    publication_id=co.get("publication_id"), computed_at=stamp)
                if trail["recorded"]:
                    revisions += 1
                elif trail["changed"]:
                    trail_missing += 1          # 台账表缺失（迁移未应用）：值已落库，但没留痕
                else:
                    unchanged += 1
        conn.commit()
    return {"cohorts": len(cohorts), **counts, "skipped": skipped,
            "revisions": revisions, "unchanged": unchanged, "trail_missing": trail_missing}


def _stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0}
    s = sorted(values)
    def pct(p: float) -> float:
        k = max(0, min(len(s) - 1, int(round(p * (len(s) - 1)))))
        return round(s[k], 6)
    return {"n": len(s), "median": round(statistics.median(s), 6),
            "mean": round(statistics.fmean(s), 6), "p25": pct(0.25), "p10": pct(0.10),
            "worst": round(s[0], 6), "best": round(s[-1], 6)}


def summary(conn, cohort_id: str | None = None, *,
            include_revisions: bool = False) -> dict[str, Any]:
    """前瞻汇总。默认排除同日修订 cohort（D-71）：修订不是新的独立预测样本。"""
    if cohort_id:
        cohorts = [dict(r) for r in conn.execute("SELECT * FROM forward_cohort WHERE cohort_id=?",
                                                 (cohort_id,))]
    else:
        cohorts = [dict(r) for r in conn.execute(
            "SELECT * FROM forward_cohort WHERE 1=1" + ("" if include_revisions else _revision_filter(conn))
            + " ORDER BY created_at")]
    out: list[dict[str, Any]] = []
    # Stage 6.14 §8：matured 不等于终值。1,722/26,862 条成熟观测在重算后数值变化，
    # 所以汇总必须同时暴露留痕规模与最近一次重算时间，否则前端会把它当定论。
    rev = {"trail_available": False, "revision_rows": 0, "revised_observations": 0,
           "last_computed_at": None}
    try:
        row = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT observation_id), MAX(computed_at)"
            " FROM forward_observation_revision").fetchone()
        # F-108：台账 computed_at 是**修订发生时刻**，与 observation.computed_at（当前
        # 值产生时刻）同名不同义。这里同时给新名字，旧键保留以免读端断裂。
        rev.update({"trail_available": True, "revision_rows": row[0] or 0,
                    "revised_observations": row[1] or 0, "last_revision_at": row[2],
                    "last_computed_at": row[2]})
    except Exception:                                          # noqa: BLE001
        pass
    matured_formal_total = 0
    months: set[str] = set()
    excess_positive = False
    today = date.fromisoformat(db.today_cn())
    for co in cohorts:
        horizons = [r[0] for r in conn.execute(
            "SELECT DISTINCT horizon_days FROM forward_observation WHERE cohort_id=?"
            " ORDER BY horizon_days", (co["cohort_id"],))]
        for h in horizons:
            # F-105：原来这里 JOIN forward_member，一个观察会被成员的每一行复制一次
            # （201,192 唯一观察 → 224,620 JOIN 行，+11.2%）。观察本身已带 cohort/fcode/
            # horizon，角色是**关系**不是观察的属性，因此单独取角色集合再按观察聚合。
            rows = [dict(r) for r in conn.execute(
                "SELECT o.* FROM forward_observation o"
                " WHERE o.cohort_id = ? AND o.horizon_days = ?", (co["cohort_id"], h))]
            roles = _member_roles(conn, co["cohort_id"])
            for r in rows:
                r["roles"] = roles.get(r["fcode"]) or set()
                r["role"] = "formal" if "formal" in r["roles"] else (
                    "control_style" if "control_style" in r["roles"] else
                    ("control_risk" if "control_risk" in r["roles"] else None))
            formal = [r["total_return_pct"] for r in rows
                      if "formal" in r["roles"] and r["status"] == "matured" and r["total_return_pct"] is not None]
            style = [r["total_return_pct"] for r in rows
                     if "control_style" in r["roles"] and r["status"] == "matured" and r["total_return_pct"] is not None]
            risk = [r["total_return_pct"] for r in rows
                    if "control_risk" in r["roles"] and r["status"] == "matured" and r["total_return_pct"] is not None]
            f_stats, s_stats, r_stats = _stats(formal), _stats(style), _stats(risk)
            excess = None
            if f_stats.get("n") and s_stats.get("n"):
                excess = round(f_stats["median"] - s_stats["median"], 6)
                if excess > 0:
                    excess_positive = True
            win = None
            if formal and style:
                base = statistics.median(style)
                win = round(100.0 * sum(1 for v in formal if v > base) / len(formal), 2)
            if f_stats.get("n"):
                matured_formal_total += f_stats["n"]
                months.add(str(co["business_date"])[:7])
            try:
                target = (date.fromisoformat(str(co["business_date"])[:10])
                          + timedelta(days=h))
            except ValueError:
                target = None
            elapsed = ((today - date.fromisoformat(str(co["business_date"])[:10])).days
                       if target else 0)
            out.append({"cohort_id": co["cohort_id"], "business_date": co["business_date"],
                        "source": co["source"], "horizon_days": h,
                        "formal": f_stats, "control_style": s_stats, "control_risk": r_stats,
                        "excess_median_pct": excess, "excess_win_rate_pct": win,
                        "maturity_date": target.isoformat() if target else None,
                        "days_to_maturity": (target - today).days if target else None,
                        "progress_pct": (max(0.0, min(100.0, round(100.0 * elapsed / h, 1)))
                                         if target and h > 0 else None),
                        "status_counts": {s: sum(1 for r in rows if r["status"] == s)
                                          for s in ("matured", "not_ready", "unverifiable")},
                        "revised_observations": sum(1 for r in rows
                                                    if (r.get("revision_no") or 0) > 0)})
    if not cohorts:
        level = 0
    elif matured_formal_total == 0:
        level = 1
    elif len(months) >= 12 and matured_formal_total >= 100 and excess_positive:
        level = 3
    else:
        level = 2
    pending = [r for r in out
               if (r.get("status_counts") or {}).get("not_ready")
               and r.get("days_to_maturity") is not None
               and r["days_to_maturity"] >= 0]
    nxt = min(pending, key=lambda r: (r["days_to_maturity"], r["horizon_days"])) if pending else None
    return {"evidence_level": level, "evidence_label": "LEVEL_%d" % level,
            "cohorts": len(cohorts), "matured_formal_observations": matured_formal_total,
            "distinct_decision_months": len(months), "rows": out, "revisions": rev,
            "next_maturity_date": nxt.get("maturity_date") if nxt else None,
            "next_maturity_days": nxt.get("days_to_maturity") if nxt else None,
            "next_maturity_horizon_days": nxt.get("horizon_days") if nxt else None,
            "note": "LEVEL_3 需 ≥12 个不同决策月份的成熟 180 天 cohort 且 ≥100 个独立样本；"
                    "LEVEL_4 需费后净收益验证，本阶段不宣称。"}

def cohort_list(conn, limit: int = 20) -> list[dict[str, Any]]:
    """cohort 一览：前端"前瞻验证"页与验收都用它看每个 cohort 的成员与观测状态。"""
    out: list[dict[str, Any]] = []
    for co in conn.execute(
            "SELECT * FROM forward_cohort ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)):
        cid = co["cohort_id"]
        members = {r["role"]: r["n"] for r in conn.execute(
            "SELECT role, COUNT(*) AS n FROM forward_member WHERE cohort_id=? GROUP BY 1", (cid,))}
        obs = {r["status"]: r["n"] for r in conn.execute(
            "SELECT status, COUNT(*) AS n FROM forward_observation WHERE cohort_id=? GROUP BY 1",
            (cid,))}
        horizons = [r[0] for r in conn.execute(
            "SELECT DISTINCT horizon_days FROM forward_observation WHERE cohort_id=? ORDER BY 1",
            (cid,))]
        out.append({"cohort_id": cid, "run_id": co["run_id"],
                    "publication_id": co["publication_id"],
                    "business_date": co["business_date"], "source": co["source"],
                    "is_revision": int(co["is_revision"]) if "is_revision" in co.keys() else 0,
                    "revision_of": co["revision_of"] if "revision_of" in co.keys() else None,
                    "universe_count": co["universe_count"],
                    "investable_count": co["investable_count"],
                    "members": members, "observations": obs, "horizons": horizons,
                    "created_at": co["created_at"]})
    return out
