"""运行上下文与基金池（第五阶段 A4：运行级不可变快照）。

历史问题（第四阶段实测，S1–S8）：
    run_context 主键是 business_date、写入用 INSERT OR REPLACE；universe_scope
    先 DELETE 再整批重写。于是同一天第二次运行会覆盖第一次的上下文，发布后的
    快照被抹掉、失败轮可以顶替已发布轮，历史无法复核。

现在的规则：
    1) 一个 daily 运行 = 一个 context_id（append-only），run_id 唯一；
    2) 基金池成员与排除原因按 context_id 保存，后续运行只新增、不改旧行；
    3) screen_run 通过 link_context 一次性绑定，绑定后不可改指；
    4) 读取一律按 run_id / screen_run_id / context_id 精确定位，
       load(business_date) 仅保留给历史与健康页，返回该日最新一条；
    5) 旧表 run_context / universe_scope 保留为历史对照，不再写入
       （build_scope 的预览路径除外，它只服务调用方预览，不是发布事实）。
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from typing import Any, Iterable

from . import coverage_evidence, coverage_policy, db, fundtypes, universe

DEFAULT_GRACE_DAYS = 90
DEFAULT_MAX_STALE_DAYS = 365
SOURCE = "universe_scope_v1"
SOURCE_V2 = "universe_v2"

SCOPE_TABLE = "universe_scope"
CONTEXT_TABLE = "run_context"
CONTEXT_V2 = "run_context_v2"
SCOPE_V2 = "universe_scope_v2"

# 运行上下文状态机：built -> linked -> published / failed / abandoned。
# 只有 published 或（尚未发布时的）linked 才能被健康页当作"当前口径"。
STATUSES = ("built", "linked", "published", "failed", "abandoned")


class ContextError(RuntimeError):
    """上下文写入违反不可变约束。"""


def _d(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def _has_table(conn, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                        (name,)).fetchone() is not None


def _has_column(conn, table: str, column: str) -> bool:
    try:
        return any(r[1] == column for r in conn.execute("PRAGMA table_info(%s)" % table))
    except Exception:  # noqa: BLE001 - 测试桩没有该表
        return False


def _cfg_scope(cfg) -> tuple[int, int]:
    v = (cfg.get("universe", default={}) or {}) if cfg is not None else {}
    return (int(v.get("grace_days", DEFAULT_GRACE_DAYS)),
            int(v.get("max_stale_days", DEFAULT_MAX_STALE_DAYS)))


def _candidates(conn, business_date: str, types=None) -> list[dict[str, Any]]:
    """候选基金及其生命周期事实（一次查询，索引定位 MIN/MAX，不扫全表）。"""
    if not _has_table(conn, "fund"):
        rows = conn.execute(
            "SELECT DISTINCT fcode FROM fund_nav_daily ORDER BY fcode").fetchall()
        return [{"fcode": r[0], "estab_date": None, "fund_status": None,
                 "first_seen_date": None,
                 "first_nav": conn.execute(
                     "SELECT MIN(nav_date) FROM fund_nav_daily WHERE fcode=?", (r[0],)).fetchone()[0],
                 "last_nav": conn.execute(
                     "SELECT MAX(nav_date) FROM fund_nav_daily WHERE fcode=?", (r[0],)).fetchone()[0],
                 "nav_on_date": 1 if conn.execute(
                     "SELECT 1 FROM fund_nav_daily WHERE fcode=? AND nav_date=? LIMIT 1",
                     (r[0], business_date)).fetchone() else 0} for r in rows]
    clause, params = fundtypes.where(types, column="f.type_group")
    has_unit = _has_column(conn, "fund_nav_daily", "unit_nav")
    unit = " AND unit_nav IS NOT NULL" if has_unit else ""
    sql = (
        "SELECT f.fcode, f.estab_date, f.fund_status, f.first_seen_date,"
        " (SELECT nav_date FROM fund_nav_daily n WHERE n.fcode=f.fcode"
        "   ORDER BY nav_date LIMIT 1) AS first_nav,"
        " (SELECT nav_date FROM fund_nav_daily n WHERE n.fcode=f.fcode"
        "   ORDER BY nav_date DESC LIMIT 1) AS last_nav,"
        " EXISTS(SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode"
        "   AND n.nav_date=?" + unit + ") AS nav_on_date"
        " FROM fund f WHERE " + clause + " ORDER BY f.fcode")
    return [dict(r) for r in conn.execute(sql, (business_date, *params))]


def classify(row: dict[str, Any], business_date: str, grace_days: int,
             max_stale_days: int) -> tuple[bool, str]:
    """返回 (是否进应披露池, 原因)。判定规则统一在 universe.classify（C 批）。

    与旧实现的差别只有一处，但很关键：estab 已知、宽限期满、从未有净值的基金
    现在进应披露池（no_nav_never），因为它本来就该有净值——把它排除等于
    "先剔除缺数据的人再算覆盖率"，90% 门槛永远达标（F-04/F-05）。
    """
    got = universe.classify(row, business_date, grace_days, max_stale_days)
    return bool(got["included"]), got["reason"]


def _lifecycle_state(row: dict[str, Any], reason: str) -> str:
    status = (row.get("fund_status") or "").strip()
    if status in ("liquidated", "merged"):
        return status
    if reason == "unknown_lifecycle" or not row.get("estab_date"):
        return "unknown_lifecycle"
    return "active"


def _compute_scope(conn, cfg, business_date: str, types=None) -> dict[str, Any]:
    """基金池 = universe.build_pools（三口径），这里只补旧调用方要的键。"""
    pools = universe.build_pools(conn, cfg, business_date, types)
    pools["universe"] = pools["should_disclose_size"]
    pools["candidates"] = pools["monitor_size"]
    pools["source"] = SOURCE_V2
    return pools


def build_scope(conn, cfg, business_date: str, types=None) -> dict[str, Any]:
    """预览路径：计算基金池并写旧表 universe_scope（兼容既有调用方/测试）。

    发布用的快照不在这里写：build() 走 run_context_v2，append-only。
    """
    scope = _compute_scope(conn, cfg, business_date, types)
    if _has_table(conn, SCOPE_TABLE):
        now = db.now_iso()
        conn.execute("DELETE FROM universe_scope WHERE business_date=?", (business_date,))
        conn.executemany(
            "INSERT OR REPLACE INTO universe_scope(business_date, fcode, included, reason,"
            " estab_date, first_nav_date, last_nav_date, nav_on_date, created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            [(business_date, m["fcode"], m["included"], m["reason"], m["estab_date"],
              m["first_nav_date"], m["last_nav_date"], m["nav_on_date"], now)
             for m in scope["members"]])
        conn.commit()
    scope.pop("members", None)
    scope.pop("candidates", None)
    return scope


def coverage(conn, codes: Iterable[str], business_date: str,
             lookback_days: int = 14) -> dict[str, Any]:
    """在给定基金池上算每个净值日的覆盖率，返回有效日。"""
    pool = list(codes)
    n = len(pool)
    bd = _d(business_date)
    if not n or not bd:
        return {"universe": n, "by_date": [], "effective_date": None}
    start = (bd - timedelta(days=max(1, int(lookback_days)))).isoformat()
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS _scope_inc(fcode TEXT PRIMARY KEY)")
    conn.execute("DELETE FROM _scope_inc")
    conn.executemany("INSERT OR REPLACE INTO _scope_inc(fcode) VALUES(?)",
                     [(c,) for c in pool])
    has_unit = _has_column(conn, "fund_nav_daily", "unit_nav")
    unit = " AND n.unit_nav IS NOT NULL" if has_unit else ""
    rows = conn.execute(
        "SELECT n.nav_date, COUNT(DISTINCT n.fcode) AS n FROM fund_nav_daily n"
        " JOIN _scope_inc s ON s.fcode=n.fcode"
        " WHERE n.nav_date BETWEEN ? AND ?" + unit +
        " GROUP BY n.nav_date ORDER BY n.nav_date DESC", (start, bd.isoformat())).fetchall()
    by_date = [{"date": r[0], "funds": int(r[1]), "coverage_pct": round(100.0 * int(r[1]) / n, 2)}
               for r in rows]
    return {"universe": n, "by_date": by_date, "lookback_days": int(lookback_days)}


def _context_id(run_id: str, business_date: str) -> str:
    return hashlib.sha1(("ctx|%s|%s" % (run_id, business_date)).encode("utf-8")).hexdigest()[:32]


def build(conn, cfg, run_id: str, business_date: str, types=None,
          min_coverage: float | None = None, lookback_days: int | None = None,
          config_hash: str | None = None,
          not_before: str | None = None) -> dict[str, Any]:
    """建立本轮运行上下文：基金池 + 有效净值日 + 覆盖率，append-only 落库。

    F-37（Stage 6.5）：`not_before` 是候选有效净值日的下界（当前已发布 nav_as_of）。
    自动 daily 路径必须传它；显式业务日的历史回放/修复路径传 None 才能选旧日期。
    """
    from . import freshness

    ctx_id = _context_id(run_id, business_date)
    if _has_table(conn, CONTEXT_V2):
        existing = conn.execute("SELECT * FROM run_context_v2 WHERE run_id=?",
                                (run_id,)).fetchone()
        if existing:
            return _ctx_from_row(conn, dict(existing))

    lookback = lookback_days or freshness.DEFAULT_LOOKBACK_DAYS
    need = (min_coverage if min_coverage is not None
            else freshness.DEFAULT_MIN_NAV_COVERAGE)
    scope = _compute_scope(conn, cfg, business_date, types)
    # C 批 F-04：分母固定为"应披露池"，并同时算出筛选池/监控池/新基金补全率。
    # 旧实现只算 included 一个口径，事后无法判断 8,088/9,215 到底是谁的比例。
    report = universe.coverage_report(conn, cfg, business_date, types,
                                      lookback_days=lookback, min_coverage=need,
                                      pools=scope, not_before=not_before)
    sd = report["should_disclose"]
    universe_n = sd["size"]
    nav_as_of = sd["effective_date"]
    coverage_pct = sd["coverage_pct"]
    covered = sd["covered"]
    # Stage 6.8 D-56：旧 90% 全量门禁选不出有效日时，用"到期 97% + 全量 88%"
    # 双门禁对最新候选日再判一次。只在这一处接管，且不倒退日期（F-37）：
    # policy 不通过就保持 nav_as_of=None，交给 daily 走等待披露分支。
    effective_basis = "legacy_90" if nav_as_of else None
    policy: dict[str, Any] = {}
    try:
        policy = coverage_policy.decide(
            conn, cfg, report, business_date, types=types, not_before=not_before,
            date_anomaly_pct=report.get("date_anomaly_pct"),
            date_anomaly_num=report.get("date_anomaly_num"),
            date_anomaly_den=report.get("date_anomaly_den"))
    except Exception as exc:                              # noqa: BLE001 - 判定失败即不放行
        policy = {"qualified": False, "blocked_by": ["decide_failed"],
                  "reason": "%s: %s" % (type(exc).__name__, exc)}
    # §8.4：模式写进快照，发布侧才能在同一档政策下判定，而不是各读各的。
    policy["mode"] = coverage_policy.mode_from_config(cfg)
    report["coverage_policy"] = policy
    if nav_as_of is None and policy.get("qualified") and policy.get("target_date"):
        nav_as_of = str(policy["target_date"])[:10]
        exact = policy.get("exact_date_coverage") or {}
        covered = int(exact.get("num") or 0)
        coverage_pct = exact.get("pct")
        sd["effective_date"] = nav_as_of
        sd["effective_coverage_pct"] = coverage_pct
        sd["effective_basis"] = "coverage_policy"
        effective_basis = "coverage_policy"
    elif nav_as_of is not None:
        sd["effective_basis"] = "legacy_90"
    now = db.now_iso()
    # Stage 6.12（F-78 / D-73 方案 A）：把"正式净值日"与它自己的覆盖证据冻在一起。
    # 证据里的 target_nav_date 必须等于这里的 nav_as_of；不一致时宁可没有有效日，
    # 也不让旧日期（例如 legacy 选的 12-04）去证明新日期（12-10）合格。
    evidence = coverage_evidence.build(
        report, business_date=business_date, nav_as_of=nav_as_of,
        universe_hash=scope["universe_hash"], context_id=ctx_id, computed_at=now)
    if nav_as_of and evidence.get("target_nav_date") != nav_as_of:
        evidence["qualified"] = False
        evidence["status"] = coverage_evidence.STATUS_UNQUALIFIED
        evidence["eligible_nav_date"] = None
        evidence["blocked_by"] = sorted(set(list(evidence.get("blocked_by") or [])
                                           + [coverage_evidence.BLOCK_DATE]))
        nav_as_of = None
        coverage_pct = None
        covered = 0
    # id 必须是**内容**哈希：既剔 computed_at（每次构建都变），也剔上一版
    # evidence_id（否则 H 吃到的是上一次的 id，历史 id 变成双哈希链，无法
    # 用内容复算校验。F-99 派生补齐时就是这样发现 ≤1.0.28 的链式 id）。
    evidence["evidence_id"] = coverage_evidence._evidence_id(
        {k: v for k, v in evidence.items() if k not in ("computed_at", "evidence_id")})
    report["coverage_evidence"] = evidence
    # 只有"policy 明确判不合格"才清空有效日（等待披露）。unbound / incomplete /
    # inconsistent 保留现有有效日作为历史状态——它们不许发布，但不该反过来把
    # 已经存在的日期抹掉，否则一次读数缺失就会让生产丢掉 nav_as_of。
    if evidence.get("status") == coverage_evidence.STATUS_UNQUALIFIED:
        # 四个字段必须一起清：只清 nav_as_of 会把旧日期的 coverage_pct /
        # covered 留在上下文里，读起来仍像"某天覆盖 100%"。
        nav_as_of, coverage_pct, covered, effective_basis = None, None, 0, None
    if _has_table(conn, CONTEXT_V2):
        cols = ["context_id", "run_id", "screen_run_id", "business_date", "nav_as_of",
                "metric_as_of", "universe_size", "covered_on_as_of", "coverage_pct",
                "universe_hash", "config_hash", "type_codes", "source", "status",
                "created_at"]
        vals = [ctx_id, run_id, None, business_date, nav_as_of, None, universe_n, covered,
                coverage_pct, scope["universe_hash"], config_hash,
                ",".join(sorted(types or [])), SOURCE_V2, "built", now]
        extra = {"screening_size": scope["screening_size"],
                 "monitor_size": scope["monitor_size"],
                 "unknown_lifecycle": scope["unknown_lifecycle"],
                 "pending_size": scope["pending_size"],
                 "stale_size": scope["stale_size"],
                 "new_fund_backfill_pct": report["new_funds"]["backfill_pct"],
                 "pools_json": json.dumps(report, ensure_ascii=False, sort_keys=True),
                 # F-78：证据本体与 id 同时落库，发布侧只做校验、不再重算
                 "coverage_evidence_json": json.dumps(evidence, ensure_ascii=False,
                                                      sort_keys=True),
                 "coverage_evidence_id": evidence.get("evidence_id"),
                 "coverage_as_of": evidence.get("target_nav_date"),
                 "latest_observed_date": evidence.get("latest_observed_date")}
        for col, val in extra.items():
            if _has_column(conn, CONTEXT_V2, col):
                cols.append(col)
                vals.append(val)
        conn.execute(
            "INSERT INTO run_context_v2(%s) VALUES(%s)"
            % (",".join(cols), ",".join("?" * len(cols))), tuple(vals))
        conn.executemany(
            "INSERT OR REPLACE INTO universe_scope_v2(context_id, fcode, included, reason,"
            " pool, estab_date, first_nav_date, last_nav_date, nav_on_date, lifecycle_state,"
            " disclosure_expected, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            [(ctx_id, m["fcode"], m["included"], m["reason"], m["pool"], m["estab_date"],
              m["first_nav_date"], m["last_nav_date"], m["nav_on_date"], m["lifecycle_state"],
              m["disclosure_expected"], now) for m in scope["members"]])
        conn.commit()
    ctx = {
        "context_id": ctx_id, "run_id": run_id, "screen_run_id": None,
        "business_date": business_date, "status": "built",
        "nav_as_of": nav_as_of, "metric_as_of": None,
        "universe": universe_n, "universe_size": universe_n,
        "screening_size": scope["screening_size"],
        "monitor_size": scope["monitor_size"],
        "unknown_lifecycle": scope["unknown_lifecycle"],
        "pending_size": scope["pending_size"],
        "stale_size": scope["stale_size"],
        "new_fund_backfill_pct": report["new_funds"]["backfill_pct"],
        "coverage_report": report,
        "coverage_policy": policy,
        "coverage_evidence": evidence,
        "coverage_evidence_id": evidence.get("evidence_id"),
        "coverage_as_of": evidence.get("target_nav_date"),
        "latest_observed_date": evidence.get("latest_observed_date"),
        "coverage_policy_mode": policy.get("mode"),
        "effective_basis": effective_basis,
        "coverage_conflicts": report["conflicts"],
        "universe_hash": scope["universe_hash"],
        "covered_on_as_of": covered, "coverage_pct": coverage_pct,
        "min_coverage_pct": round(100.0 * need, 2),
        "not_before": not_before,
        "by_date": sd["by_date"][:30], "by_reason": scope["by_reason"],
        "grace_days": scope["grace_days"], "max_stale_days": scope["max_stale_days"],
        "source": SOURCE_V2, "type_codes": list(types or []),
        "included": scope["included"], "excluded": scope["excluded"],
        "scope": scope,
    }
    return ctx


def _ctx_from_row(conn, row: dict[str, Any]) -> dict[str, Any]:
    """把库行还原成调用方熟悉的 ctx 形状（含 included/excluded）。"""
    ctx = dict(row)
    ctx["universe"] = ctx.get("universe_size")
    ctx["scope"] = {"universe": ctx.get("universe_size"),
                    "by_reason": _reason_counts(conn, ctx.get("context_id")),
                    "grace_days": DEFAULT_GRACE_DAYS,
                    "max_stale_days": DEFAULT_MAX_STALE_DAYS}
    ctx["by_reason"] = ctx["scope"]["by_reason"]
    ctx["included"] = scope_codes_for_context(conn, ctx.get("context_id"))
    ctx["excluded"] = [{"fcode": r["fcode"], "reason": r["reason"]}
                       for r in _scope_rows(conn, ctx.get("context_id")) if not r["included"]]
    return ctx


def _reason_counts(conn, context_id: str | None) -> dict[str, int]:
    if not context_id or not _has_table(conn, SCOPE_V2):
        return {}
    return {r[0]: int(r[1]) for r in conn.execute(
        "SELECT reason, COUNT(*) FROM universe_scope_v2 WHERE context_id=?"
        " GROUP BY reason ORDER BY reason", (context_id,))}


def _scope_rows(conn, context_id: str | None) -> list[dict[str, Any]]:
    if not context_id or not _has_table(conn, SCOPE_V2):
        return []
    return [dict(r) for r in conn.execute(
        "SELECT * FROM universe_scope_v2 WHERE context_id=? ORDER BY fcode", (context_id,))]


def scope_codes_for_context(conn, context_id: str | None) -> list[str]:
    if not context_id or not _has_table(conn, SCOPE_V2):
        return []
    return [r[0] for r in conn.execute(
        "SELECT fcode FROM universe_scope_v2 WHERE context_id=? AND included=1"
        " ORDER BY fcode", (context_id,))]


def load(conn, business_date: str) -> dict[str, Any] | None:
    """读回该业务日最新一份上下文（历史/健康页；发布门禁请用 load_by_run）。"""
    if _has_table(conn, CONTEXT_V2):
        row = conn.execute(
            "SELECT * FROM run_context_v2 WHERE business_date=?"
            " ORDER BY created_at DESC, rowid DESC LIMIT 1", (business_date,)).fetchone()
        if row:
            return _ctx_from_row(conn, dict(row))
    if not _has_table(conn, CONTEXT_TABLE):
        return None
    row = conn.execute("SELECT * FROM run_context WHERE business_date=?",
                       (business_date,)).fetchone()
    return dict(row) if row else None


def latest(conn) -> dict[str, Any] | None:
    """最近一份上下文（按 business_date，不按 created_at：补跑会写更晚的时间）。"""
    if _has_table(conn, CONTEXT_V2):
        row = conn.execute(
            "SELECT * FROM run_context_v2 ORDER BY business_date DESC, created_at DESC,"
            " rowid DESC LIMIT 1").fetchone()
        if row:
            return _ctx_from_row(conn, dict(row))
    if not _has_table(conn, CONTEXT_TABLE):
        return None
    row = conn.execute(
        "SELECT * FROM run_context ORDER BY business_date DESC, created_at DESC LIMIT 1"
    ).fetchone()
    return dict(row) if row else None


def latest_published(conn) -> dict[str, Any] | None:
    """当前已发布 publication 精确关联的上下文。

    第四阶段 S3/S7：失败轮与未完成轮会以更晚的 created_at 出现在 latest() 里，
    健康页因此可能把一次崩溃当成"当前口径"。这里只认 publication.context_id。
    """
    if _has_table(conn, CONTEXT_V2) and _has_column(conn, "publication", "context_id"):
        row = conn.execute(
            "SELECT c.* FROM publication p JOIN run_context_v2 c ON c.context_id=p.context_id"
            " WHERE p.status='committed' ORDER BY p.generation DESC LIMIT 1").fetchone()
        if row:
            return _ctx_from_row(conn, dict(row))
    if _has_table(conn, CONTEXT_V2):
        row = conn.execute(
            "SELECT * FROM run_context_v2 WHERE status='published'"
            " ORDER BY business_date DESC, created_at DESC LIMIT 1").fetchone()
        if row:
            return _ctx_from_row(conn, dict(row))
    return None


def link_context(conn, context_id: str, screen_run_id: str | None) -> None:
    """把 screen_run 一次性绑定到上下文；已绑定到别的 run 直接报错。"""
    if not context_id or not screen_run_id or not _has_table(conn, CONTEXT_V2):
        return
    row = conn.execute("SELECT screen_run_id, status FROM run_context_v2 WHERE context_id=?",
                       (context_id,)).fetchone()
    if row is None:
        raise ContextError("context_not_found: %s" % context_id)
    current = row["screen_run_id"]
    if current and current != screen_run_id:
        raise ContextError("context_already_linked: %s -> %s (new %s)"
                           % (context_id, current, screen_run_id))
    conn.execute(
        "UPDATE run_context_v2 SET screen_run_id=?, status=CASE WHEN status='built'"
        " THEN 'linked' ELSE status END WHERE context_id=?",
        (screen_run_id, context_id))
    if _has_table(conn, "screen_run") and _has_column(conn, "screen_run", "context_id"):
        conn.execute("UPDATE screen_run SET context_id=? WHERE run_id=?"
                     " AND (context_id IS NULL OR context_id='')",
                     (context_id, screen_run_id))
    conn.commit()


def link_screen_run(conn, business_date: str, screen_run_id: str | None) -> None:
    """兼容入口：绑定该业务日最新一份尚未绑定的上下文。"""
    if not screen_run_id:
        return
    if _has_table(conn, CONTEXT_V2):
        row = conn.execute(
            "SELECT context_id FROM run_context_v2 WHERE business_date=?"
            " AND screen_run_id IS NULL ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (business_date,)).fetchone()
        if row:
            link_context(conn, row[0], screen_run_id)
            return
    if not _has_table(conn, CONTEXT_TABLE):
        return
    if not _has_column(conn, CONTEXT_TABLE, "screen_run_id"):
        return
    conn.execute("UPDATE run_context SET screen_run_id=? WHERE business_date=?",
                 (screen_run_id, business_date))
    conn.commit()


def load_by_run(conn, run_id: str) -> dict[str, Any] | None:
    """按 run_id（daily 或 screen 的）精确读回上下文。"""
    if not run_id:
        return None
    # 第一优先：screen_run 自己记着 context_id（A4，唯一且不可被"当天最新"覆盖）。
    if _has_table(conn, "screen_run") and _has_column(conn, "screen_run", "context_id") \
            and _has_table(conn, CONTEXT_V2):
        row = conn.execute(
            "SELECT context_id FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
        if row and row["context_id"]:
            ctx_row = conn.execute("SELECT * FROM run_context_v2 WHERE context_id=?",
                                   (row["context_id"],)).fetchone()
            if ctx_row:
                return _ctx_from_row(conn, dict(ctx_row))
    if _has_table(conn, CONTEXT_V2):
        row = conn.execute(
            "SELECT * FROM run_context_v2 WHERE screen_run_id=? OR run_id=?"
            " ORDER BY CASE WHEN screen_run_id=? THEN 0 ELSE 1 END, created_at DESC LIMIT 1",
            (run_id, run_id, run_id)).fetchone()
        if row:
            return _ctx_from_row(conn, dict(row))
    if not _has_table(conn, CONTEXT_TABLE):
        return None
    if _has_column(conn, CONTEXT_TABLE, "screen_run_id"):
        row = conn.execute(
            "SELECT * FROM run_context WHERE screen_run_id=? OR run_id=?"
            " ORDER BY CASE WHEN screen_run_id=? THEN 0 ELSE 1 END LIMIT 1",
            (run_id, run_id, run_id)).fetchone()
    else:
        row = conn.execute("SELECT * FROM run_context WHERE run_id=?", (run_id,)).fetchone()
    return dict(row) if row else None


def scope_codes(conn, business_date: str) -> list[str]:
    """已落库的纳入代码；优先新快照，回退旧表（历史日）。"""
    if _has_table(conn, CONTEXT_V2) and _has_table(conn, SCOPE_V2):
        row = conn.execute(
            "SELECT context_id FROM run_context_v2 WHERE business_date=?"
            " ORDER BY created_at DESC, rowid DESC LIMIT 1", (business_date,)).fetchone()
        if row:
            codes = scope_codes_for_context(conn, row[0])
            if codes:
                return codes
    if not _has_table(conn, SCOPE_TABLE):
        return []
    return [r[0] for r in conn.execute(
        "SELECT fcode FROM universe_scope WHERE business_date=? AND included=1"
        " ORDER BY fcode", (business_date,))]


def record_metric_as_of(conn, business_date: str, metric_as_of: str | None) -> None:
    """兼容入口：给该业务日最新一份上下文回填 metric_as_of（只允许写一次）。"""
    if _has_table(conn, CONTEXT_V2):
        row = conn.execute(
            "SELECT context_id, metric_as_of FROM run_context_v2 WHERE business_date=?"
            " ORDER BY created_at DESC, rowid DESC LIMIT 1", (business_date,)).fetchone()
        if row:
            set_metric_as_of(conn, row["context_id"], metric_as_of)
            return
    if not _has_table(conn, CONTEXT_TABLE):
        return
    conn.execute("UPDATE run_context SET metric_as_of=? WHERE business_date=?",
                 (metric_as_of, business_date))
    conn.commit()


def set_metric_as_of(conn, context_id: str, metric_as_of: str | None) -> None:
    if not context_id or not _has_table(conn, CONTEXT_V2):
        return
    row = conn.execute("SELECT metric_as_of FROM run_context_v2 WHERE context_id=?",
                       (context_id,)).fetchone()
    if row is None:
        raise ContextError("context_not_found: %s" % context_id)
    current = row["metric_as_of"]
    if current and metric_as_of and current != metric_as_of:
        raise ContextError("metric_as_of_already_set: %s %s != %s"
                           % (context_id, current, metric_as_of))
    if current == metric_as_of:
        return
    conn.execute("UPDATE run_context_v2 SET metric_as_of=? WHERE context_id=?",
                 (metric_as_of, context_id))
    conn.commit()


def mark_status(conn, context_id: str, status: str, completed: bool = False) -> None:
    """推进上下文状态；published/failed 是终态，不允许被后续轮改写。"""
    if not context_id or not _has_table(conn, CONTEXT_V2):
        return
    if status not in STATUSES:
        raise ContextError("bad_context_status: %s" % status)
    row = conn.execute("SELECT status FROM run_context_v2 WHERE context_id=?",
                       (context_id,)).fetchone()
    if row is None:
        raise ContextError("context_not_found: %s" % context_id)
    current = row["status"]
    if current in ("published", "failed", "abandoned") and status != current:
        raise ContextError("context_terminal: %s is %s, cannot become %s"
                           % (context_id, current, status))
    conn.execute(
        "UPDATE run_context_v2 SET status=?, completed_at=CASE WHEN ? THEN ? ELSE completed_at END"
        " WHERE context_id=?", (status, 1 if completed else 0, db.now_iso(), context_id))
    conn.commit()


def context_scope(conn, context_id: str) -> list[dict[str, Any]]:
    return _scope_rows(conn, context_id)
