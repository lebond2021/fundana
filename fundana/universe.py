"""基金池三口径（C 批 F-04 / F-05 / F-16）。

第四阶段实测的口径缺陷：覆盖率分母用的是"已经纳入的基金"。classify 把
no_nav_never（estab 已知、从没净值）与 unknown_lifecycle（estab 缺失、从没
净值）直接排除，于是 90% 门槛的分母只剩"本来就天天有净值"的基金——
先剔除缺数据的人，再统计剩下的人有多完整，门槛永远达标。

这里把池子显式拆开，谁进分母、谁只做对照写死：

    monitor           采集监控池：在册基金全量（含清盘、停更、未知生命周期）
    should_disclose   应披露池：business_date 当天按规则应有净值的基金
                      —— **90% 门槛唯一的分母**
    screening         有效筛选池：应披露池中当天确有净值的基金（screen 实际消费）
    unknown           未知生命周期：estab 缺失且从未有净值
    pending           宽限期内：estab 在 grace_days 内且尚无净值（建仓期）
    stale             长期停更：最近净值早于 max_stale_days
    lifecycle         已确认清盘/合并

规则（不调整 grace_days / max_stale_days，只把它们的作用说清楚）：
    1) 清盘/合并、成立日晚于业务日、当天才被发现 → 不进应披露池；
    2) estab 缺失且从未有净值 → unknown，保留在监控池与缺口探测里，
       既不判无效、也不冒充"已确认应披露"；
    3) estab 在宽限期内且从未有净值 → pending，宽限期满后自动转为
       no_nav_never 并计入应披露池（那时缺的就是真缺口）；
    4) 最近净值早于 max_stale_days → stale，留监控池、单列统计；
    5) 其余（有近期净值，无论当天有没有）→ 应披露池。

未知生命周期不得静默消失：unknown 的只数在 ctx、健康页、缺口队列里都有一栏。
"""
from __future__ import annotations

import hashlib
from datetime import date, timedelta
from typing import Any, Iterable

from . import fundtypes

POOL_MONITOR = "monitor"
POOL_SHOULD_DISCLOSE = "should_disclose"
POOL_SCREENING = "screening"
POOL_UNKNOWN = "unknown"
POOL_PENDING = "pending"
POOL_STALE = "stale"
POOL_LIFECYCLE = "lifecycle"

POOLS = (POOL_MONITOR, POOL_SHOULD_DISCLOSE, POOL_SCREENING, POOL_UNKNOWN,
         POOL_PENDING, POOL_STALE, POOL_LIFECYCLE)

DEFAULT_GRACE_DAYS = 90
DEFAULT_MAX_STALE_DAYS = 365
DEFAULT_NEW_FUND_DAYS = 30
DEFAULT_MIN_NAV_COVERAGE = 0.90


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


def scope_params(cfg) -> tuple[int, int]:
    v = (cfg.get("universe", default={}) or {}) if cfg is not None else {}
    return (int(v.get("grace_days", DEFAULT_GRACE_DAYS)),
            int(v.get("max_stale_days", DEFAULT_MAX_STALE_DAYS)))


def candidates(conn, business_date: str, types=None) -> list[dict[str, Any]]:
    """候选基金及其生命周期事实（一次查询，不扫净值全表）。"""
    if not _has_table(conn, "fund"):
        rows = conn.execute(
            "SELECT DISTINCT fcode FROM fund_nav_daily ORDER BY fcode").fetchall()
        out = []
        for r in rows:
            first = conn.execute("SELECT MIN(nav_date) FROM fund_nav_daily WHERE fcode=?",
                                 (r[0],)).fetchone()[0]
            last = conn.execute("SELECT MAX(nav_date) FROM fund_nav_daily WHERE fcode=?",
                                (r[0],)).fetchone()[0]
            on_date = 1 if conn.execute(
                "SELECT 1 FROM fund_nav_daily WHERE fcode=? AND nav_date=? LIMIT 1",
                (r[0], business_date)).fetchone() else 0
            out.append({"fcode": r[0], "estab_date": None, "fund_status": None,
                        "first_seen_date": None, "first_nav": first, "last_nav": last,
                        "nav_on_date": on_date})
        return out
    clause, params = fundtypes.where(types, column="f.type_group")
    has_unit = _has_column(conn, "fund_nav_daily", "unit_nav")
    unit = " AND unit_nav IS NOT NULL" if has_unit else ""

    def col(name: str) -> str:
        """缺列按 NULL 处理：旧库/测试桩不该因为 schema 不全直接 500。"""
        return "f.%s" % name if _has_column(conn, "fund", name) else "NULL"

    sql = (
        "SELECT f.fcode, %s AS estab_date, %s AS fund_status, %s AS first_seen_date,"
        " %s AS estab_verified_at, %s AS estab_source," % (
            col("estab_date"), col("fund_status"), col("first_seen_date"),
            col("estab_verified_at"), col("estab_source")) +
        " (SELECT nav_date FROM fund_nav_daily n WHERE n.fcode=f.fcode"
        "   ORDER BY nav_date LIMIT 1) AS first_nav,"
        " (SELECT nav_date FROM fund_nav_daily n WHERE n.fcode=f.fcode"
        "   ORDER BY nav_date DESC LIMIT 1) AS last_nav,"
        " EXISTS(SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode"
        "   AND n.nav_date=?" + unit + ") AS nav_on_date"
        " FROM fund f WHERE " + clause + " ORDER BY f.fcode")
    return [dict(r) for r in conn.execute(sql, (business_date, *params))]


def _estab_verified(row: dict[str, Any]) -> bool:
    """成立日是否已被官方证据核验（fund.estab_verified_at / estab_source）。

    两种记号任一成立即算核验：写入了核验时刻，或来源被标成 official/announcement。
    缺省（NULL）一律算未核验——元数据存在不等于事实确认。
    """
    if str(row.get("estab_verified_at") or "").strip():
        return True
    src = str(row.get("estab_source") or "").strip().lower()
    # estab-verify 把出处写成 "<kind>:<evidence>"，取前缀判种类
    return src.split(":", 1)[0] in ("official", "announcement", "verified")


def classify(row: dict[str, Any], business_date: str, grace_days: int = DEFAULT_GRACE_DAYS,
             max_stale_days: int = DEFAULT_MAX_STALE_DAYS) -> dict[str, Any]:
    """单只基金的池归属与披露预期。

    返回 {"included", "reason", "pool", "lifecycle_state", "disclosure_expected"}：
    included 与旧实现语义一致（= 应披露池成员，screen 消费的就是它），
    pool 才是三口径的细分归属。
    """
    status = (row.get("fund_status") or "").strip()
    estab = _d(row.get("estab_date"))
    bd = _d(business_date)
    last = _d(row.get("last_nav"))
    seen = _d(row.get("first_seen_date"))
    state = "active"

    def out(included: bool, reason: str, pool: str, expected: str,
            life: str = "active") -> dict[str, Any]:
        return {"included": 1 if included else 0, "reason": reason, "pool": pool,
                "lifecycle_state": life, "disclosure_expected": expected}

    if status in ("liquidated", "merged"):
        return out(False, "lifecycle_" + status, POOL_LIFECYCLE, "no", status)
    if estab and bd and estab > bd:
        # F-83/F-103（D-105 B）：未来成立日只有在**核验过官方证据**时才能把基金移出
        # 义务池。未核验的未来日期（尤其 2027-01-01 这类占位值）按"生命周期未知"
        # 保守计入分母——否则一个没核对过的日期就能把覆盖率悄悄做上去。
        if _estab_verified(row):
            return out(False, "not_yet_effective", POOL_MONITOR, "no", "not_yet_effective")
        return out(True, "estab_future_unverified", POOL_UNKNOWN, "unknown",
                   "unknown_lifecycle")
    if seen and bd and seen >= bd:
        # 本轮才发现的基金：下一轮才进池。只用它做"分母稳定"的一天缓冲，
        # 不用它推断成立日、应披露日或真实状态。
        return out(False, "discovered_today", POOL_MONITOR, "no", "new")
    if last is None:
        if estab is None:
            # 元数据缺失 ≠ 已确认无效（D3）：照常进应披露池当分母，单列 unknown 统计。
            # 若把它排除出分母，就等于"用缺元数据把 90% 门槛做上去"，正是 D1 禁止的。
            return out(True, "unknown_lifecycle", POOL_UNKNOWN, "unknown",
                       "unknown_lifecycle")
        if bd and (bd - estab).days <= max(0, grace_days):
            # 宽限期内仍进应披露池（老口径如此，且更保守）：它确实"该有净值"，
            # 只是缺口在 gap 统计里按 pending 单列、不算成数据质量事故。
            return out(True, "grace_new_fund", POOL_PENDING, "grace", "grace")
        # 宽限期满仍无净值：这是真缺口，必须进应披露池当分母，不能剔除。
        return out(True, "no_nav_never", POOL_SHOULD_DISCLOSE, "yes", "active")
    if bd and (bd - last).days > max(1, max_stale_days):
        return out(False, "stale_no_nav", POOL_STALE, "no", "stale")
    # reason 保持 "included"（老口径与既有报表都按它汇总），当天有没有净值
    # 只影响 pool 归属：有 = screening（screen 真正消费的），没有 = should_disclose。
    if row.get("nav_on_date"):
        return out(True, "included", POOL_SCREENING, "yes", "active")
    return out(True, "included", POOL_SHOULD_DISCLOSE, "yes", "active")


def build_pools(conn, cfg, business_date: str, types=None) -> dict[str, Any]:
    """算出三口径池成员与统计。不改库，调用方决定怎么落。"""
    grace, stale = scope_params(cfg)
    rows = candidates(conn, business_date, types)
    members: list[dict[str, Any]] = []
    by_reason: dict[str, int] = {}
    by_state: dict[str, int] = {}
    by_pool: dict[str, int] = {p: 0 for p in POOLS}
    included: list[str] = []
    screening: list[str] = []
    unknown: list[str] = []
    excluded: list[dict[str, Any]] = []
    for r in rows:
        got = classify(r, business_date, grace, stale)
        reason = got["reason"]
        by_reason[reason] = by_reason.get(reason, 0) + 1
        by_state[got["lifecycle_state"]] = by_state.get(got["lifecycle_state"], 0) + 1
        by_pool[got["pool"]] = by_pool.get(got["pool"], 0) + 1
        if got["pool"] == POOL_UNKNOWN:
            unknown.append(r["fcode"])
        if got["included"]:
            included.append(r["fcode"])
            if r.get("nav_on_date"):
                screening.append(r["fcode"])
        else:
            excluded.append({"fcode": r["fcode"], "reason": reason,
                             "pool": got["pool"], "estab_date": r.get("estab_date"),
                             "last_nav": r.get("last_nav")})
        members.append({
            "fcode": r["fcode"], "included": got["included"], "reason": reason,
            "pool": got["pool"], "estab_date": r.get("estab_date"),
            "first_nav_date": r.get("first_nav"), "last_nav_date": r.get("last_nav"),
            "nav_on_date": int(r.get("nav_on_date") or 0),
            "lifecycle_state": got["lifecycle_state"],
            "disclosure_expected": got["disclosure_expected"],
        })
    return {
        "business_date": business_date,
        "members": members,
        "included": included,
        "screening": screening,
        "unknown": unknown,
        "excluded": excluded,
        "by_reason": by_reason,
        "by_state": by_state,
        "by_pool": by_pool,
        "monitor_size": len(rows),
        "should_disclose_size": len(included),
        "screening_size": len(screening),
        "unknown_lifecycle": len(unknown),
        "pending_size": by_pool.get(POOL_PENDING, 0),
        "stale_size": by_pool.get(POOL_STALE, 0),
        "lifecycle_size": by_pool.get(POOL_LIFECYCLE, 0),
        "universe_hash": hashlib.sha1("\n".join(included).encode("utf-8")).hexdigest(),
        "should_disclose_hash": hashlib.sha1(
            "\n".join(included).encode("utf-8")).hexdigest(),
        "screening_hash": hashlib.sha1("\n".join(screening).encode("utf-8")).hexdigest(),
        "grace_days": grace,
        "max_stale_days": stale,
    }


def _pool_coverage(conn, codes: Iterable[str], business_date: str,
                   lookback_days: int = 14) -> dict[str, Any]:
    """池内逐日覆盖（薄封装，复用 runcontext.coverage 的临时表实现）。"""
    from . import runcontext
    return runcontext.coverage(conn, list(codes), business_date, lookback_days=lookback_days)


def _evidence_block(conn, day: str | None) -> dict[str, Any]:
    """某净值日的行级日期证据构成（0053）。老库无列时如实报不可用。"""
    if not day:
        return {"available": False, "date": None}
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(fund_nav_daily)")}
    except Exception:                                        # noqa: BLE001
        return {"available": False, "date": day}
    if "date_evidence" not in cols:
        return {"available": False, "date": day}
    counts = {r[0]: int(r[1]) for r in conn.execute(
        "SELECT COALESCE(date_evidence,'legacy'), COUNT(*) FROM fund_nav_daily"
        " WHERE nav_date=? GROUP BY 1", (day,))}
    proven = counts.get("change", 0) + counts.get("prev_pair", 0)
    unproven = counts.get("flat_unproven", 0) + counts.get("unproven_no_reference", 0)
    total = proven + unproven
    return {"available": True, "date": day, "by_evidence": counts, "proven": proven,
            "unproven": unproven, "legacy": counts.get("legacy", 0),
            "unproven_ratio": round(unproven / total, 4) if total else None}


def _effective(by_date: list[dict[str, Any]], universe: int, need: float,
               not_before: str | None = None) -> dict[str, Any] | None:
    """阈值内最新的净值日。

    F-37（Stage 6.5）：`not_before` = 当前已发布 publication 的 nav_as_of。自动 daily
    路径下候选有效净值日不得早于它——2026-12-09 21:30 生产事故就是这里没有下界，
    12-09 覆盖 88.19% 不达标后一路退到 12-04（94.47%），拿旧日期重算了 25,179 条
    历史指标并生成了错误的正式筛选轮（publication_older_than_current 才拦住发布）。
    """
    if not universe:
        return None
    for r in by_date:
        if not_before and str(r["date"]) < str(not_before):
            continue
        if r["funds"] / universe >= need:
            return r
    return None


def coverage_report(conn, cfg, business_date: str, types=None,
                    lookback_days: int = 14,
                    min_coverage: float = DEFAULT_MIN_NAV_COVERAGE,
                    new_fund_days: int = DEFAULT_NEW_FUND_DAYS,
                    pools: dict[str, Any] | None = None,
                    not_before: str | None = None) -> dict[str, Any]:
    """三口径覆盖率报告：主口径 = 应披露池，其余单列 + 冲突告警。

    返回结构固定，健康页与门禁共用，避免两处各算一套分母（F-16）。
    """
    pools = pools or build_pools(conn, cfg, business_date, types)
    need = float(min_coverage)
    should = pools["should_disclose_size"]
    screen_n = pools["screening_size"]
    monitor_n = pools["monitor_size"]

    sd_cov = _pool_coverage(conn, pools["included"], business_date, lookback_days)
    sc_cov = _pool_coverage(conn, pools["screening"], business_date, lookback_days)
    mo_cov = _pool_coverage(conn, [m["fcode"] for m in pools["members"]],
                            business_date, lookback_days)

    # F-37（Stage 6.3）：有效净值日的分母只算"有净值历史的成员"。
    # 2026-12-09 生产实测：应披露池 8,742 只（当天新发现 514 只，其中 483 只
    # 从无净值），12-09 覆盖 7,771/8,742 = 88.96% < 90%，有效净值日因此被回退到
    # 12-04；随后跨源校验拿 12-09 快照去比 12-04 净值，1,923 只被判
    # date_shift_suspected（22.95% > 5%）→ 发布被 date alignment 阻断。
    # 从未披露的基金回答不了"哪一天是全市场的有效净值日"，它属于 never_nav
    # 缺口队列（如实计入 coverage_pct，不从这里消失）；把它留在日期分母里只会
    # 让有效日随新基金入库不断倒退。
    eligible = sum(1 for m in pools["members"]
                   if m.get("included") and m.get("first_nav_date"))
    if eligible:
        sd_by_date = [{**r, "eligible": eligible,
                       "coverage_pct_eligible": round(100.0 * r["funds"] / eligible, 2)}
                      for r in sd_cov["by_date"]]
    else:
        sd_by_date = sd_cov["by_date"]
    # Stage 6.6 / P0-1：两件事分开。
    #   选日（effective_date）：分母 = eligible（有净值历史的成员）。这是 F-37
    #     的成果——从无净值的新基金回答不了"哪天是全市场有效净值日"，把它们
    #     留在日期分母里只会让有效日随新基金入库不断倒退。
    #   发布资格（publish_qualified）：分母 = 应披露池**全量**，90% 门槛只认这个。
    #     选日合格但全量不足 → 允许继续等披露，不允许发布新榜单。
    # Stage 6.4 把发布资格也换成 eligible，等于用口径把 90% 做上去（12-09 全量
    # 89.42% 却发布了新榜单），这里把它拆回来。
    sd_eff = _effective(sd_by_date, eligible or should, need, not_before=not_before)
    # 有效日用的是"有净值历史的成员"分母（eligible），下载/门槛判定必须同源，
    # 否则会出现"有效日=12-09（eligible 口径 90.4%）但覆盖率报 88.17%"的自相矛盾。
    # 两个口径都留在 by_date 里，各自写清分母，谁也别冒充谁。
    sc_eff = _effective(sc_cov["by_date"], screen_n, need, not_before=not_before)
    mo_eff = _effective(mo_cov["by_date"], monitor_n, need, not_before=not_before)

    def _at(by_date: list[dict[str, Any]], day: str) -> dict[str, Any] | None:
        """业务日当天的实际覆盖（没有当天行就取最近一天）。

        它和 effective_date 是两件事：覆盖率要如实报出"今天只到 33%"，
        effective_date 才回答"哪一天够 90%"。旧实现两者混用，
        覆盖率一跌破门槛就变成 None，看起来像"没数据"。
        """
        if not by_date:
            return None
        return next((r for r in by_date if r["date"] == day), by_date[0])

    # 两套数各有各的用途，别混：
    #   coverage_pct        = 发布点（有效净值日）当天的覆盖，回答"这一版数据够不够"
    #   current_coverage_pct = 业务日当天（没有就取最近一天）的覆盖，回答"现在缺多少"
    # 有效日不存在时两者都退到业务日，避免健康页显示 None 像"没数据"。
    sd_now = _at(sd_cov["by_date"], sd_eff["date"] if sd_eff else business_date)
    sc_now = _at(sc_cov["by_date"], sc_eff["date"] if sc_eff else business_date)
    mo_now = _at(mo_cov["by_date"], mo_eff["date"] if mo_eff else business_date)
    sd_cur = _at(sd_cov["by_date"], business_date)
    sc_cur = _at(sc_cov["by_date"], business_date)
    mo_cur = _at(mo_cov["by_date"], business_date)

    def _pct(row: dict[str, Any] | None) -> float | None:
        return round(row["coverage_pct"], 2) if row else None

    # P0-1：发布资格用同一日期的**全量**覆盖率复核（sd_cov 就是全量分母）。
    _full_at_eff = next((r for r in sd_cov["by_date"]
                         if sd_eff and r["date"] == sd_eff["date"]), None)
    full_pct_eff = _pct(_full_at_eff)
    publish_qualified = bool(sd_eff and full_pct_eff is not None
                             and full_pct_eff >= need * 100.0)

    # 新发现基金的补全率：最近 new_fund_days 天首次入库的基金里，业务日当天
    # 已有净值的比例。它只回答"新基金有没有被采集到"，不进 90% 门槛。
    new_codes = [m["fcode"] for m in pools["members"]
                 if (m.get("first_nav_date") or "") and _d(m.get("first_nav_date")) is not None]
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS _uni_new(fcode TEXT PRIMARY KEY)")
    conn.execute("DELETE FROM _uni_new")
    since = (_d(business_date) - timedelta(days=max(1, int(new_fund_days)))) \
        if _d(business_date) else None
    if since and _has_table(conn, "fund") and _has_column(conn, "fund", "first_seen_date"):
        rows = conn.execute(
            "SELECT f.fcode FROM fund f WHERE f.first_seen_date >= ? AND f.first_seen_date <= ?",
            (since.isoformat(), business_date)).fetchall()
        new_codes = [r[0] for r in rows]
    if new_codes:
        conn.executemany("INSERT OR REPLACE INTO _uni_new(fcode) VALUES(?)",
                         [(c,) for c in new_codes])
    has_unit = _has_column(conn, "fund_nav_daily", "unit_nav")
    unit = " AND n.unit_nav IS NOT NULL" if has_unit else ""
    new_with_nav = 0
    if new_codes:
        new_with_nav = int(conn.execute(
            "SELECT COUNT(DISTINCT n.fcode) FROM fund_nav_daily n"
            " JOIN _uni_new u ON u.fcode=n.fcode WHERE n.nav_date=?" + unit,
            (business_date,)).fetchone()[0] or 0)
    backfill_pct = round(100.0 * new_with_nav / len(new_codes), 2) if new_codes else None

    conflicts: list[str] = []
    sd_pct = _pct(sd_cur)
    sc_pct = _pct(sc_cur)
    if sd_pct is not None and sc_pct is not None and sd_pct < need * 100 <= sc_pct:
        conflicts.append(
            "denominator_gap: 筛选池 %.2f%% 达标但应披露池只有 %.2f%%"
            "（差 %d 只无净值，被旧口径排除）" % (sc_pct, sd_pct, should - screen_n))
    if pools["unknown_lifecycle"]:
        conflicts.append(
            "unknown_lifecycle_in_denominator: %d 只生命周期未知（estab_date 缺失）"
            "已计入应披露分母，需补全档案" % pools["unknown_lifecycle"])

    return {
        "business_date": business_date,
        "min_coverage_pct": round(100.0 * need, 2),
        "lookback_days": int(lookback_days),
        "primary_pool": POOL_SHOULD_DISCLOSE,
        "not_before": not_before,
        "should_disclose": {
            "size": should, "covered": sd_now["funds"] if sd_now else None,
            "coverage_pct": _pct(sd_now), "effective_date": sd_eff["date"] if sd_eff else None,
            # effective_coverage_pct = 选日口径（eligible 分母），沿用历史语义，
            # 健康页/API 一直读它；发布门槛改读 publish_coverage_pct（全量分母）。
            "effective_coverage_pct": (sd_eff.get("coverage_pct_eligible")
                                       if sd_eff and sd_eff.get("coverage_pct_eligible") is not None
                                       else _pct(sd_eff)),
            "publish_coverage_pct": full_pct_eff,
            "publish_qualified": publish_qualified,
            "publish_blocker": (None if publish_qualified else
                                ("no_effective_date" if not sd_eff
                                 else "coverage_below_publish_threshold")),
            # 诊断口径：同一天按 eligible 分母算出来的百分比，不参与门槛判定。
            "effective_coverage_pct_eligible": next(
                (r.get("coverage_pct_eligible") for r in sd_by_date
                 if sd_eff and r["date"] == sd_eff["date"]), None),
            "current_coverage_pct": _pct(sd_cur),
            "current_covered": sd_cur["funds"] if sd_cur else None,
            "by_date": sd_by_date,
            "by_date_denominator": {"should_disclose": should, "eligible": eligible},
        },
        "screening": {
            "size": screen_n, "covered": sc_now["funds"] if sc_now else None,
            "coverage_pct": _pct(sc_now), "effective_date": sc_eff["date"] if sc_eff else None,
            "current_coverage_pct": _pct(sc_cur),
        },
        "monitor": {
            "size": monitor_n, "covered": mo_now["funds"] if mo_now else None,
            "coverage_pct": _pct(mo_now), "effective_date": mo_eff["date"] if mo_eff else None,
            "current_coverage_pct": _pct(mo_cur),
        },
        "date_evidence": _evidence_block(conn, sd_eff["date"] if sd_eff else None),
        "new_funds": {
            "window_days": int(new_fund_days), "size": len(new_codes),
            "with_nav": new_with_nav, "backfill_pct": backfill_pct,
        },
        "excluded": {
            "unknown_lifecycle": pools["unknown_lifecycle"],
            "grace_new_fund": pools["pending_size"],
            "stale_no_nav": pools["stale_size"],
            "lifecycle": pools["lifecycle_size"],
            "by_reason": dict(sorted(pools["by_reason"].items())),
        },
        "conflicts": conflicts,
        "pools": {"monitor": monitor_n, "should_disclose": should,
                  "screening": screen_n, "unknown": pools["unknown_lifecycle"]},
    }
