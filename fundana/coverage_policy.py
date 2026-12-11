"""覆盖率口径策略（Stage 6.8 · 方案 C 受控双门禁，纯函数 + 只读）。

为什么需要它
------------
90% 全量应披露池门禁在非周五结构性不可达：12-03 89.33%、12-04 94.95%、
12-07/08/09 约 89.3~89.5%。真实原因不是数据缺失，而是披露节奏本身（周更、
定开、新发现缓冲）让"全量应披露池"在任意一天都不可能 90% 有净值。于是
门禁从"数据够不够"变成了"今天是周几"。

本模块把门禁拆成两条正交的线，参数按用户批准的试点值固定：

    due 线  到期应披露覆盖率 >= DUE_MIN(0.97)
            —— 回答"今天本该披露的基金，披露全了吗"
    full 线 全量指定日期覆盖率 >= FULL_MIN(0.88)
            —— 保护线，回答"整个池子今天到底有多少数据"
    date    日期异常率 <= DATE_ANOMALY_MAX(0.05) —— 原门禁不变

硬约束（写进代码，不靠调用方自觉）
----------------------------------
1) 未知披露规则（unknown_schedule）、无净值历史（no_series）、生命周期不明
   （unknown_lifecycle）**不得静默排除**：它们始终留在全量分母里，并在 by_class
   与 params 里单独计数；到期分母按保守口径把它们计入（irregular / unknown
   一律视为 due，宁可多试一次，也不把真缺口标成"不该披露"）。
2) 到期分母必须含 unknown 与 inferred（保守计入），单独计数但不清零。
   只有 lifecycle_pending（宽限期 / 本轮新发现 / 已清盘合并）可以不计入到期
   分母——它们是"还没到承诺时间"，不是"覆盖不够"，且必须在 by_class 里报数。
3) 不能靠 grace 扩大提高覆盖率：grace_days / new_fund_days 只透传 navcadence
   的既有默认值，本模块不提供任何放宽入口；调用方传入更大的 grace 只会在
   params 里如实记录，并抬高 lifecycle_pending 计数，不会让任何一只基金消失。
4) 不能靠改分类提高覆盖率：schedule_class 一律来自 navcadence.classify（纯历史
   推断），本模块不重写、不覆盖、不"修"分类；inferred 的基金照样计入到期分母。
5) 比率一律给分子/分母（num/den/pct），禁止只给百分比——只给百分比的口径
   无法被复核，也无法解释"分母变了还是分子变了"。

只读、纯函数：不建表、不写库、不修改任何既有模块。gate 的接线由主代理负责，
本模块不被 daily 直接调用。
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable

try:                                            # 作为包导入（gate / daily）
    from fundana import navcadence, universe
except ImportError:                             # 单文件执行（回放脚本内联）
    from . import navcadence, universe            # type: ignore[no-redef]

POLICY_VERSION = "coverage-policy-2026.12.1"
DUE_MIN = 0.97
FULL_MIN = 0.88
DATE_ANOMALY_MAX = 0.05

LEGACY_MIN = 0.90                 # 对照用的旧门禁（全量应披露池 90%）
DEFAULT_LOOKBACK_DAYS = navcadence.DEFAULT_LOOKBACK_DAYS
DEFAULT_GRACE_DAYS = navcadence.DEFAULT_GRACE_DAYS
DEFAULT_NEW_FUND_DAYS = navcadence.DEFAULT_NEW_FUND_DAYS
DEFAULT_OVERDUE_WINDOW_DAYS = navcadence.DEFAULT_OVERDUE_WINDOW_DAYS
# F-83：到期风险观察窗（不是门禁阈值，只用于"提前看到"）
DUE_RISK_ESTAB_DAYS = 30        # 成立超过 30 天仍无任何净值 → 应披露却无序列
DUE_RISK_NOTICE_DAYS = 14       # 新发现宽限还剩 <=14 天 → 提醒即将进到期分母

DAILY = navcadence.DAILY
WEEKLY = navcadence.WEEKLY
IRREGULAR = navcadence.IRREGULAR
LIFECYCLE_PENDING = navcadence.LIFECYCLE_PENDING
UNKNOWN_SCHEDULE = navcadence.UNKNOWN_SCHEDULE
CLASSES = navcadence.CLASSES
NO_SERIES = "no_series"           # 口径内的展示分桶：窗口内一条净值都没有

# 日期证据：0053 起写入。proven 才算"该日净值被证实"；legacy/NULL 是"当初没采证据"，
# 不等于"净值是假的"——所以按证明力分三档，不把 legacy 直接判成未披露。
EVIDENCE_PROVEN = ("change", "prev_pair", "provider_dated")
EVIDENCE_UNPROVEN = ("flat_unproven", "unproven_no_reference")
EVIDENCE_LEGACY = ("legacy",)

BLOCK_FULL = "full_coverage_below_88"
BLOCK_DUE = "due_coverage_below_97"
BLOCK_DATE = "date_anomaly_above_5pct"
BLOCK_EMPTY = "empty_universe"

# 政策模式（Stage 6.10 §8.4）：三档必须能被显式区分，任何一档都不能靠"另一档
# 恰好通过"静默放行。
#   legacy       只认旧 90% 全量线（历史行为，对照用，不代表受控试点）
#   active_pilot 只认双门禁（到期 97% + 全量 88% + 日期异常 5%）。旧 90% 在这里
#                是**读数**不是资格：旧线通过但到期线不足 → 仍不放行（这正是
#                §8.4 禁止的"旧规则绕过到期保护线"）。默认档。
#   formal       永久正式政策：旧线与双门禁必须同时通过（转正后启用）。
MODE_LEGACY = "legacy"
MODE_PILOT = "active_pilot"
MODE_FORMAL = "formal"
MODES = (MODE_LEGACY, MODE_PILOT, MODE_FORMAL)
DEFAULT_MODE = MODE_PILOT


def normalize_mode(value: Any) -> str:
    """把配置/上下文里的模式写法收敛到三档；未知值按默认档处理并如实回报。"""
    v = str(value or "").strip().lower()
    if v in MODES:
        return v
    if v in ("pilot", "activepilot", "active-pilot"):
        return MODE_PILOT
    if v in ("strict", "permanent"):
        return MODE_FORMAL
    return DEFAULT_MODE


def mode_from_config(cfg) -> str:
    """配置入口只有一个：collect.coverage_policy_mode（缺省 active_pilot）。"""
    try:
        return normalize_mode(cfg.get("collect", "coverage_policy_mode",
                                      default=DEFAULT_MODE))
    except Exception:                                     # noqa: BLE001 - 配置缺失
        return DEFAULT_MODE


def gate_decision(mode: str, *, legacy_qualified: bool | None,
                  policy: dict[str, Any] | None) -> dict[str, Any]:
    """发布资格的唯一判定函数（纯函数，daily 与手工发布共用）。

    返回值里的 allowed 只由 mode 决定，调用方不得再对 allowed 做"或"运算：
    §8.4 的缺陷就是 daily 与 publish 各自写了一次 legacy_ok or policy_ok。
    """
    mode = normalize_mode(mode)
    pol = policy or {}
    policy_ok = bool(pol.get("qualified"))
    legacy_ok = bool(legacy_qualified)
    pol_blocked = [str(x) for x in (pol.get("blocked_by") or [])]
    out: dict[str, Any] = {
        "mode": mode,
        "allowed": False,
        "legacy_qualified": legacy_ok,
        "legacy_known": legacy_qualified is not None,
        "policy_qualified": policy_ok,
        "policy_blocked_by": pol_blocked,
        "policy_target_date": pol.get("target_date"),
        "blocked_by": [],
        "notes": [],
    }
    if mode == MODE_LEGACY:
        out["allowed"] = legacy_ok
        if not legacy_ok:
            out["blocked_by"] = ["legacy_below_90"]
            if not out["legacy_known"]:
                out["notes"].append("legacy_readout_missing")
    elif mode == MODE_PILOT:
        out["allowed"] = policy_ok
        if not policy_ok:
            out["blocked_by"] = pol_blocked or ["policy_unqualified"]
            if legacy_ok:
                # 旧线通过而到期线不足：明确记录"旧线不构成放行理由"。
                out["blocked_by"] = list(dict.fromkeys(out["blocked_by"] + ["legacy_pass_not_accepted_in_pilot"]))
        elif legacy_ok:
            out["notes"].append("legacy_also_passed")
        else:
            out["notes"].append("legacy_failed_pilot_admits")
    else:                                                 # formal
        out["allowed"] = bool(legacy_ok and policy_ok)
        if not out["allowed"]:
            if not legacy_ok:
                out["blocked_by"].append("legacy_below_90")
            if not policy_ok:
                out["blocked_by"] = list(dict.fromkeys(
                    out["blocked_by"] + (pol_blocked or ["policy_unqualified"])))
    out["blocked_by"] = [b for b in out["blocked_by"] if b]
    return out


def gate_from_pools(pools: dict[str, Any] | None, mode: str = DEFAULT_MODE) -> dict[str, Any]:
    """从 run_context 的 pools 快照还原一次发布判定（手工发布路径复用）。"""
    pools = pools or {}
    sd = pools.get("should_disclose") or {}
    legacy = sd.get("publish_qualified")
    return gate_decision(mode, legacy_qualified=(None if legacy is None else bool(legacy)),
                         policy=pools.get("coverage_policy") or {})

# 到期口径的分类规则（写死，调用方不能改）：
#   daily / weekly  按日历（周末、非披露星期几 → 不计入）
#   irregular       无稳定节奏，无法证明"今天不该披露" → 计入（保守）
#   unknown_schedule 未知披露规则 → 计入（保守，且单独计数）
#   lifecycle_pending 宽限期/本轮新发现/已清盘 → 不计入，但必须报数
DUE_ALWAYS = (IRREGULAR, UNKNOWN_SCHEDULE)
NOT_DUE_CLASSES = (LIFECYCLE_PENDING,)


def _d(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def _ratio(num: int, den: int) -> dict[str, Any]:
    """比率统一结构：分子/分母/百分比（分母为 0 时 pct=None）。"""
    return {"num": int(num), "den": int(den),
            "pct": round(100.0 * num / den, 2) if den else None}


def _pass_at_least(num: int, den: int, threshold: float) -> bool:
    """整数交叉相乘比较，避免 0.88/0.97 的浮点边界把 88.00% 判成不达标。"""
    if den <= 0:
        return False
    return num * 100 >= round(threshold * 100) * den


def _at_most(num: int, den: int, threshold: float) -> bool:
    if den <= 0:
        return False
    return num * 100 <= round(threshold * 100) * den


def _evidence_map(conn, day: str) -> dict[str, str]:
    """某净值日的行级日期证据（fcode -> date_evidence）。无该列时返回空表。"""
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(fund_nav_daily)")}
    except Exception:                                     # noqa: BLE001 - 测试桩
        return {}
    if "date_evidence" not in cols:
        return {}
    out: dict[str, str] = {}
    for fcode, ev in conn.execute(
            "SELECT fcode, COALESCE(date_evidence, 'legacy') FROM fund_nav_daily"
            " WHERE nav_date=?", (day,)):
        out[str(fcode)] = str(ev)
    return out


def _evidence_level(ev: str | None) -> str:
    if ev in EVIDENCE_UNPROVEN:
        return "unproven"
    if ev in EVIDENCE_PROVEN:
        return "proven"
    return "legacy"          # 无证据列 / 0053 之前的老行 / NULL


def _cadence_strength(cls: str, row: dict[str, Any]) -> str:
    """分类证据强度：strong（系列本身足够硬）/ weak（间隔推断，样本薄）。"""
    obs = int(row.get("obs") or 0)
    if cls == DAILY:
        share = row.get("share_le3_td")
        if obs >= 20 and share is not None and float(share) >= 0.8:
            return "strong"
        return "weak"
    if cls == WEEKLY:
        share = row.get("share_4_7_td")
        if obs >= 8 and share is not None and float(share) >= 0.6:
            return "strong"
        return "weak"
    return "weak"


# 到期判定口径（F-60 修复，2026-12-10）
#   calendar          今天按日历就是应披露日（daily 工作日 / weekly 命中星期几）
#   carryover_missed  今天不是日历日，但上一次应披露日没有净值 → 携带到期
#   weekly_no_cadence weekly 没有可用的星期几证据 → 无法证明"今天不该披露"，保守计入
#   conservative_class irregular / unknown_schedule 一律计入
#   lifecycle_pending 宽限期/新发现/已清盘 → 不计入，单独报数
# 携带到期是关键：只按"今天是不是周五"判定，会让一只连续三周没披露的周频基金
# 永远显示 not_due —— 分母因此永远看不到它，覆盖率也就永远虚高。
DUE_BASIS_CALENDAR = "calendar"
DUE_BASIS_CARRYOVER = "carryover_missed"
DUE_BASIS_WEEKLY_NO_CADENCE = "weekly_no_cadence"
DUE_BASIS_CONSERVATIVE = "conservative_class"
DUE_BASIS_LIFECYCLE = "lifecycle_pending"
DUE_BASIS_NOT_DUE = "not_due_calendar"
WEEKLY_STALE_TD = 30             # 周频基金超过这么多交易日没净值就单独计数


def _due_basis(cls: str, expected: bool, *, cadence_missing: bool,
               missed_expected: bool) -> str:
    """给出"为什么算/不算到期"的唯一口径标签（纯函数）。"""
    if cls in (DAILY, WEEKLY):
        if expected:
            return DUE_BASIS_CALENDAR
        if cadence_missing:
            return DUE_BASIS_WEEKLY_NO_CADENCE
        if missed_expected:
            return DUE_BASIS_CARRYOVER
        return DUE_BASIS_NOT_DUE
    if cls in DUE_ALWAYS:
        return DUE_BASIS_CONSERVATIVE
    if cls in NOT_DUE_CLASSES:
        return DUE_BASIS_LIFECYCLE
    return DUE_BASIS_NOT_DUE


def _is_due(cls: str, basis: str) -> bool:
    if basis in (DUE_BASIS_CALENDAR, DUE_BASIS_CARRYOVER,
                 DUE_BASIS_WEEKLY_NO_CADENCE, DUE_BASIS_CONSERVATIVE):
        return True
    return False


def _not_due_reason(cls: str, expected: bool, reason: str,
                    basis: str = DUE_BASIS_NOT_DUE) -> str | None:
    if cls in (DAILY, WEEKLY) and not expected:
        if basis == DUE_BASIS_NOT_DUE:
            if cls == WEEKLY:
                return "not_disclosure_day_weekly_offcadence"
            return "not_disclosure_day_weekend"
    if cls in NOT_DUE_CLASSES:
        if reason == "not_active":
            return "lifecycle_not_active"
        if reason == "within_grace":
            return "grace_window"
        if reason == "newly_discovered":
            return "newly_discovered"
        return "lifecycle_pending"
    return None


def _nav_td_since(last_nav: str | None, as_of: date) -> int | None:
    d0 = _d(last_nav)
    return navcadence.weekdays_between(d0, as_of) if d0 else None


def _latest_expected_within(cls: str, cadence_wd: int | None,
                            as_of: date, window_days: int) -> date | None:
    """窗口内最后一个"应披露日"（仅 daily/weekly 有确定日历）。"""
    if cls not in (DAILY, WEEKLY) or not as_of:
        return None
    start = as_of - timedelta(days=int(window_days))
    cur = as_of
    while cur >= start:
        if navcadence.expected_on(cls, cur, cadence_wd):
            return cur
        cur -= timedelta(days=1)
    return None


def build_row(member: dict[str, Any], meta: dict[str, Any], dates: Iterable[Any],
              as_of: str, evidence: dict[str, str] | None, *,
              grace_days: int = DEFAULT_GRACE_DAYS,
              new_fund_days: int = DEFAULT_NEW_FUND_DAYS,
              overdue_window_days: int = DEFAULT_OVERDUE_WINDOW_DAYS) -> dict[str, Any]:
    """单只基金的口径行（纯函数，classify_funds 与历史回放共用同一实现）。

    member 是 universe.build_pools 的成员行（fcode/included/reason/pool/
    estab_date/first_nav_date/last_nav_date/nav_on_date），dates 是 as_of 之前
    （含）的净值日期（PIT，绝不含未来），这是两条口径唯一的成员来源。
    """
    asof_d = _d(as_of)
    dates = [str(x)[:10] for x in dates]
    code = str(member["fcode"])
    mstatus = str(meta.get("fund_status") or "active")
    info = navcadence.classify(
        dates, as_of, active=(mstatus == "active"), estab=meta.get("estab_date"),
        first_seen=meta.get("first_seen_date"), grace_days=grace_days,
        new_fund_days=new_fund_days)
    cls = str(info["schedule_class"])
    reason = str(info.get("reason") or "")
    cadence_wd = info.get("cadence_weekday")
    expected = navcadence.expected_on(cls, as_of, cadence_wd)
    nav_on = bool(member.get("nav_on_date"))
    in_pool = bool(member.get("included"))
    ev_code = (evidence or {}).get(code)
    ev_kind = _evidence_level(ev_code)
    strength = _cadence_strength(cls, info)
    last_nav = str(member.get("last_nav_date") or "")[:10] or None

    # 携带到期：窗口内最后一个应披露日已经过去，而最后一条净值早于它。
    # 先算 latest_exp（下面还要用来判 overdue），让 due 与 overdue 用同一把尺子。
    latest_exp = _latest_expected_within(cls, cadence_wd, asof_d,
                                         overdue_window_days) if asof_d else None
    last_nav_d = _d(last_nav)
    missed_expected = bool(latest_exp is not None and last_nav_d is not None
                           and last_nav_d < latest_exp)
    cadence_missing = bool(cls == WEEKLY and cadence_wd is None)
    basis = _due_basis(cls, expected, cadence_missing=cadence_missing,
                       missed_expected=missed_expected)
    due = in_pool and _is_due(cls, basis)
    if not in_pool:
        excluded = "pool_excluded:%s" % (member.get("reason") or "unknown")
    elif due:
        excluded = None
    else:
        excluded = _not_due_reason(cls, expected, reason, basis)

    if not in_pool:
        level = "excluded_from_pool"
    elif cls == LIFECYCLE_PENDING:
        level = "lifecycle_pending"
    elif cls == UNKNOWN_SCHEDULE:
        level = "unknown_schedule"
    elif nav_on:
        level = "verified_disclosed" if ev_kind != "unproven" else "unverified_disclosed"
    elif due:
        # 当天没有净值：只有"分类证据足够硬"时，才敢说这次缺席是已核实的缺口；
        # 仅靠间隔推断出来的节奏（样本薄 / irregular）只能算 inferred。
        level = "verified_absent" if strength == "strong" else "inferred_schedule"
    else:
        level = "inferred_schedule"

    td_since = _nav_td_since(last_nav, asof_d) if asof_d else None
    usable = td_since is not None and td_since <= navcadence.tolerance_td(cls)
    overdue_candidate = bool(in_pool and latest_exp is not None and last_nav)
    overdue = bool(overdue_candidate and last_nav_d < latest_exp)
    weekly_stale = bool(cls == WEEKLY and td_since is not None
                        and td_since > WEEKLY_STALE_TD)

    return {
        "fcode": code,
        "pool": member.get("pool"),
        "pool_reason": member.get("reason"),
        "in_pool": in_pool,
        "schedule_class": cls,
        "schedule_reason": reason,
        "expected_on_date": bool(expected),
        "due": due,
        "due_basis": basis,
        "missed_expected": missed_expected,
        "latest_expected": latest_exp.isoformat() if latest_exp else None,
        "nav_on_date": nav_on,
        "verified": level == "verified_disclosed",
        "excluded_reason": excluded,
        "evidence_level": level,
        "evidence": ev_code,
        "evidence_kind": ev_kind,
        "cadence_strength": strength,
        "cadence_weekday": cadence_wd,
        "obs": int(info.get("obs") or 0),
        "median_gap_td": info.get("median_gap_td"),
        "median_gap_natural": info.get("median_gap_natural"),
        "share_le3_td": info.get("share_le3_td"),
        "share_4_7_td": info.get("share_4_7_td"),
        "first_nav_date": str(member.get("first_nav_date") or "")[:10] or None,
        "last_nav_date": last_nav,
        "estab_date": meta.get("estab_date"),
        "first_seen_date": str(meta.get("first_seen_date") or "")[:10] or None,
        "fund_status": mstatus,
        "nav_td_since": td_since,
        "weekly_stale": weekly_stale,
        "usable": bool(usable),
        "overdue_candidate": overdue_candidate,
        "overdue": overdue,
    }


def classify_funds(conn, cfg, business_date: str, as_of: str | None = None, *,
                   types=None, lookback_days: int = DEFAULT_LOOKBACK_DAYS,
                   grace_days: int = DEFAULT_GRACE_DAYS,
                   new_fund_days: int = DEFAULT_NEW_FUND_DAYS,
                   overdue_window_days: int = DEFAULT_OVERDUE_WINDOW_DAYS,
                   pools: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """逐只基金给出 schedule_class / evidence_level / 是否计入到期分母。

    成员集合唯一来源 = universe.build_pools（应披露池 + 被排除者都在返回里，
    excluded_reason 说明谁为什么不在分母里，不做任何静默过滤）。
    """
    business_date = str(business_date)[:10]
    as_of = str(as_of or business_date)[:10]
    pools = pools or universe.build_pools(conn, cfg, business_date, types)
    codes = [str(m["fcode"]) for m in pools["members"]]
    hist = navcadence.load_histories(conn, codes, as_of, lookback_days)
    meta = navcadence.load_meta(conn, codes)
    evidence = _evidence_map(conn, as_of)
    rows = []
    for m in pools["members"]:
        code = str(m["fcode"])
        rows.append(build_row(m, meta.get(code) or {}, hist.get(code, []), as_of,
                              evidence, grace_days=grace_days,
                              new_fund_days=new_fund_days,
                              overdue_window_days=overdue_window_days))
    return rows


def summarize(rows: list[dict[str, Any]], business_date: str, as_of: str, *,
              date_anomaly_pct: float | None = None,
              date_anomaly_num: int | None = None,
              date_anomaly_den: int | None = None,
              params: dict[str, Any] | None = None) -> dict[str, Any]:
    """把逐基金行聚合成固定结构的双门禁结论（纯函数，不碰数据库）。

    到期覆盖率分子只认"当天确有净值且日期证据不是明确未证实"的行；
    legacy/NULL（0053 之前没采证据）不算未证实，否则所有历史日的净值都会被
    判成"没披露"——日期的可信度交给 5% 异常率门禁，覆盖率只回答"有没有"。
    """
    business_date = str(business_date)[:10]
    as_of = str(as_of)[:10]
    asof_d = _d(as_of)
    pool_rows = [r for r in rows if r["in_pool"]]
    pool_n = len(pool_rows)
    covered = sum(1 for r in pool_rows if r["nav_on_date"])

    due_rows = [r for r in pool_rows if r["due"]]
    due_n = len(due_rows)
    due_cov = sum(1 for r in due_rows
                  if r["nav_on_date"] and r["evidence_kind"] != "unproven")
    strict_due_cov = sum(1 for r in due_rows
                         if r["nav_on_date"] and r["evidence_kind"] == "proven")
    expected_rows = [r for r in pool_rows
                     if r["schedule_class"] in (DAILY, WEEKLY) and r["expected_on_date"]]
    exp_n = len(expected_rows)
    exp_hit = sum(1 for r in expected_rows if r["nav_on_date"])
    usable = sum(1 for r in pool_rows if r["usable"])
    over_cand = [r for r in pool_rows if r["overdue_candidate"]]
    over_num = sum(1 for r in over_cand if r["overdue"])

    # by_class 以 schedule_class 为准（分类是唯一维度），no_series 只作为
    # "窗口内一条净值都没有"的叠加计数：它和 unknown_schedule 不是互斥关系，
    # 硬把 no_series 当第四个类会把 lifecycle_pending 的真实归属抹掉。
    by_class: dict[str, dict[str, Any]] = {}
    basis_mix: dict[str, int] = {}
    weekly_stale = 0
    for r in pool_rows:
        key = r["schedule_class"]
        b = by_class.setdefault(key, {"n": 0, "due": 0, "due_covered": 0,
                                      "expected_on_date": 0, "nav_on_date": 0,
                                      "not_due": 0, "verified": 0,
                                      "unknown_or_unverified": 0, "no_series": 0,
                                      "due_calendar": 0, "due_carryover": 0,
                                      "due_no_cadence": 0, "weekly_stale": 0})
        b["n"] += 1
        b["nav_on_date"] += 1 if r["nav_on_date"] else 0
        b["verified"] += 1 if r["verified"] else 0
        b["expected_on_date"] += 1 if r["expected_on_date"] else 0
        if r["obs"] == 0 and not r["last_nav_date"]:
            b["no_series"] += 1
        basis = str(r.get("due_basis") or "")
        basis_mix[basis] = basis_mix.get(basis, 0) + 1
        if r.get("weekly_stale"):
            b["weekly_stale"] += 1
            weekly_stale += 1
        if r["due"]:
            b["due"] += 1
            if basis == DUE_BASIS_CALENDAR:
                b["due_calendar"] += 1
            elif basis == DUE_BASIS_CARRYOVER:
                b["due_carryover"] += 1
            elif basis == DUE_BASIS_WEEKLY_NO_CADENCE:
                b["due_no_cadence"] += 1
            if r["nav_on_date"] and r["evidence_kind"] != "unproven":
                b["due_covered"] += 1
            else:
                b["unknown_or_unverified"] += 1
        else:
            b["not_due"] += 1

    excused: dict[str, int] = {}
    for r in rows:
        if r["in_pool"] and not r["due"]:
            key = str(r["excluded_reason"] or "not_due")
            excused[key] = excused.get(key, 0) + 1

    # F-83（§7.2）：2027-01-07 不是"成立日"，它是 first_seen(2026-12-08) + 30 天
    # 新发现宽限的到期点。宽限期内的基金可以暂时不进到期分母，但必须在
    # due_risk 里带上到期日，并且**不能**因为"供应商查不到净值"就当成无需披露：
    # 渠道空数据不是无需披露的证据（D-70）。
    due_risk: dict[str, Any] = {"should_disclose_no_series": [], "grace_expiring": [],
                                "not_yet_effective": [], "unknown_disclosure": 0}
    for r in pool_rows:
        estab = _d(r.get("estab_date"))
        seen = _d(r.get("first_seen_date"))
        no_series = int(r.get("obs") or 0) == 0 and not r.get("last_nav_date")
        if estab and asof_d and estab > asof_d:
            due_risk["not_yet_effective"].append({"fcode": r["fcode"],
                                                 "estab_date": estab.isoformat()})
        elif no_series and estab and (asof_d - estab).days > DUE_RISK_ESTAB_DAYS:
            due_risk["should_disclose_no_series"].append(
                {"fcode": r["fcode"], "estab_date": estab.isoformat(),
                 "days_since_estab": (asof_d - estab).days,
                 "availability": "NO_VENDOR_NAV_SERIES"})
        if r["schedule_class"] == LIFECYCLE_PENDING and seen:
            # 到期分母的进入日是 first_seen + 30 **之后**的第一天：
            # navcadence 用 (as_of - first_seen).days <= 30 判 pending，
            # 所以 2026-12-08 那批真正进分母是 2027-01-08（第 31 天）。
            after = seen + timedelta(days=int(DEFAULT_NEW_FUND_DAYS) + 1)
            if 0 <= (after - asof_d).days <= DUE_RISK_NOTICE_DAYS:
                due_risk["grace_expiring"].append({"fcode": r["fcode"],
                                                   "first_seen_date": seen.isoformat(),
                                                   "due_after": after.isoformat(),
                                                   "days_left": (after - asof_d).days})
        if r["schedule_class"] == UNKNOWN_SCHEDULE:
            due_risk["unknown_disclosure"] += 1
    due_risk["counts"] = {k: len(v) for k, v in due_risk.items() if isinstance(v, list)}
    due_risk["note"] = ("宽限期内的基金暂不计入到期分母，但到期日在 due_risk 里可见；"
                        "供应商无净值序列 ≠ 无需披露，should_disclose_no_series 必须人工核"
                        "（D-70）。")

    unknown_count = sum(1 for r in pool_rows
                        if r["schedule_class"] == UNKNOWN_SCHEDULE)
    no_series_count = sum(1 for r in pool_rows
                          if r["obs"] == 0 and not r["last_nav_date"])
    ev_kinds = {"proven": 0, "legacy": 0, "unproven": 0}
    for r in pool_rows:
        ev_kinds[r["evidence_kind"]] = ev_kinds.get(r["evidence_kind"], 0) + 1

    blocked: list[str] = []
    if pool_n <= 0:
        blocked.append(BLOCK_EMPTY)
    if not _pass_at_least(covered, pool_n, FULL_MIN):
        blocked.append(BLOCK_FULL)
    if not _pass_at_least(due_cov, due_n, DUE_MIN):
        blocked.append(BLOCK_DUE)
    if date_anomaly_pct is not None and not _at_most(
            int(round(float(date_anomaly_pct) * 100000)), 100000, DATE_ANOMALY_MAX):
        blocked.append(BLOCK_DATE)

    p = dict(params or {})
    p.update({
        "policy_version": POLICY_VERSION,
        "due_min": DUE_MIN, "full_min": FULL_MIN, "date_anomaly_max": DATE_ANOMALY_MAX,
        "legacy_min": LEGACY_MIN,
        "due_definition": ("due = daily/weekly 按日历命中 + irregular/unknown 保守计入；"
                           "lifecycle_pending（宽限/新发现/清盘）不计入但单独报数"),
        "grace_excused": excused,
        "evidence_mix": ev_kinds,
        "strict_due_covered": strict_due_cov,
        "due_basis_mix": basis_mix,
        "weekly_stale_over_30td": weekly_stale,
        "date_anomaly": _ratio(date_anomaly_num or 0, date_anomaly_den or 0)
        if date_anomaly_num is not None else None,
        "notes": ("到期分母含 unknown 与 inferred（保守计入），单独计数但不清零；"
                  "不得以扩大 grace_days 提高覆盖率"),
    })

    return {
        "policy_version": POLICY_VERSION,
        "business_date": business_date,
        "as_of": as_of,
        "full_universe_size": pool_n,
        "due_universe_size": due_n,
        "verified_due_covered": due_cov,
        "unknown_or_unverified_due": due_n - due_cov,
        "exact_date_coverage": _ratio(covered, pool_n),
        "expected_disclosure_coverage": _ratio(exp_hit, exp_n),
        "usable_nav_coverage": _ratio(usable, pool_n),
        "overdue_disclosure_rate": _ratio(over_num, len(over_cand)),
        "unknown_schedule_count": unknown_count,
        "legacy_coverage_90": {**_ratio(covered, pool_n),
                               "threshold_pct": round(100.0 * LEGACY_MIN, 2),
                               "pass": _pass_at_least(covered, pool_n, LEGACY_MIN)},
        "due_threshold": DUE_MIN,
        "full_threshold": FULL_MIN,
        "due_pass": bool(_pass_at_least(due_cov, due_n, DUE_MIN)),
        "full_pass": bool(_pass_at_least(covered, pool_n, FULL_MIN)),
        "qualified": not blocked,
        "blocked_by": blocked,
        "by_class": by_class,
        "due_risk": due_risk,
        "due_basis_mix": basis_mix,
        "weekly_stale_over_30td": weekly_stale,
        "params": {**p,
                   "no_series_count": no_series_count,
                   "pool_size": pool_n,
                   "covered_on_date": covered},
    }


def evaluate_day(conn, cfg, business_date: str, *, as_of: str | None = None,
                 types=None, lookback_days: int = DEFAULT_LOOKBACK_DAYS,
                 grace_days: int = DEFAULT_GRACE_DAYS,
                 new_fund_days: int = DEFAULT_NEW_FUND_DAYS,
                 overdue_window_days: int = DEFAULT_OVERDUE_WINDOW_DAYS,
                 date_anomaly_pct: float | None = None,
                 date_anomaly_num: int | None = None,
                 date_anomaly_den: int | None = None,
                 min_coverage: float = LEGACY_MIN,
                 lookback_cover_days: int = 14,
                 pools: dict[str, Any] | None = None) -> dict[str, Any]:
    """一天的双门禁结论（只读）。返回固定结构，比率一律带 num/den。

    除了本模块的到期/全量两条线，还会调用 navcadence.evaluate 与
    universe.coverage_report 做同源复核：前者给五口径，后者给旧 90% 门禁读数。
    两者与本模块的差异写进 params["cross_check"]，不影响判定，但绝不隐瞒。
    """
    business_date = str(business_date)[:10]
    as_of = str(as_of or business_date)[:10]
    pools = pools or universe.build_pools(conn, cfg, business_date, types)
    rows = classify_funds(conn, cfg, business_date, as_of, types=types,
                          lookback_days=lookback_days, grace_days=grace_days,
                          new_fund_days=new_fund_days,
                          overdue_window_days=overdue_window_days, pools=pools)
    out = summarize(rows, business_date, as_of,
                    date_anomaly_pct=date_anomaly_pct,
                    date_anomaly_num=date_anomaly_num,
                    date_anomaly_den=date_anomaly_den,
                    params={"lookback_days": lookback_days,
                            "grace_days": grace_days,
                            "new_fund_days": new_fund_days,
                            "overdue_window_days": overdue_window_days})

    # 同源复核（只读、不参与判定）
    try:
        nav = navcadence.evaluate(conn, cfg, business_date, as_of=as_of, types=types,
                                  lookback_days=lookback_days, grace_days=grace_days,
                                  overdue_window_days=overdue_window_days)
        cov = nav.get("coverage") or {}
        check = {
            "exact_date": cov.get("exact_date"),
            "expected_disclosure": cov.get("expected_disclosure"),
            "usable_nav": cov.get("usable_nav"),
            "overdue_disclosure_rate": cov.get("overdue_disclosure_rate"),
            "pool_size": (nav.get("pool") or {}).get("size"),
            "match": {
                "exact": (cov.get("exact_date") or {}).get("num") == out["exact_date_coverage"]["num"],
                "expected": (cov.get("expected_disclosure") or {}).get("num")
                == out["expected_disclosure_coverage"]["num"],
                "usable": (cov.get("usable_nav") or {}).get("num") == out["usable_nav_coverage"]["num"],
                "pool": (nav.get("pool") or {}).get("size") == out["full_universe_size"],
            },
        }
    except Exception as exc:                              # noqa: BLE001 - 复核不得阻断
        check = {"error": "%s: %s" % (type(exc).__name__, exc)}
    try:
        rep = universe.coverage_report(conn, cfg, business_date, types,
                                       lookback_days=lookback_cover_days,
                                       min_coverage=min_coverage, pools=pools)
        sd = rep.get("should_disclose") or {}
        check.update({
            "publish_coverage_pct": sd.get("publish_coverage_pct"),
            "current_coverage_pct": sd.get("current_coverage_pct"),
            "effective_date": sd.get("effective_date"),
            "publish_qualified": sd.get("publish_qualified"),
            "coverage_conflicts": rep.get("conflicts"),
        })
    except Exception as exc:                              # noqa: BLE001
        check["report_error"] = "%s: %s" % (type(exc).__name__, exc)
    out["params"]["cross_check"] = check
    return out


def evaluate_date(conn, cfg, target_date: str, *, types=None,
                  date_anomaly_pct: float | None = None,
                  date_anomaly_num: int | None = None,
                  date_anomaly_den: int | None = None,
                  lookback_days: int = DEFAULT_LOOKBACK_DAYS,
                  grace_days: int = DEFAULT_GRACE_DAYS,
                  new_fund_days: int = DEFAULT_NEW_FUND_DAYS,
                  overdue_window_days: int = DEFAULT_OVERDUE_WINDOW_DAYS,
                  pools: dict[str, Any] | None = None) -> dict[str, Any]:
    """针对"某个具体日期"算双门禁结论（轻量版：不做 evaluate_day 的同源复核）。

    target_date 既是成员判定所依据的业务日，也是证据截断日（PIT）——不允许
    用 target_date 之后的净值反向证明当天披露齐了。
    """
    target_date = str(target_date)[:10]
    pools = pools or universe.build_pools(conn, cfg, target_date, types)
    rows = classify_funds(conn, cfg, target_date, target_date, types=types,
                          lookback_days=lookback_days, grace_days=grace_days,
                          new_fund_days=new_fund_days,
                          overdue_window_days=overdue_window_days, pools=pools)
    return summarize(rows, target_date, target_date,
                     date_anomaly_pct=date_anomaly_pct,
                     date_anomaly_num=date_anomaly_num,
                     date_anomaly_den=date_anomaly_den,
                     params={"lookback_days": lookback_days,
                             "grace_days": grace_days,
                             "new_fund_days": new_fund_days,
                             "overdue_window_days": overdue_window_days,
                             "target_date": target_date})


def decide(conn, cfg, report: dict[str, Any], business_date: str, *,
           types=None, not_before: str | None = None,
           date_anomaly_pct: float | None = None,
           date_anomaly_num: int | None = None,
           date_anomaly_den: int | None = None,
           lookback_days: int = DEFAULT_LOOKBACK_DAYS) -> dict[str, Any]:
    """在"旧 90% 全量门禁选不出有效日"时，用双门禁对最新候选日再做一次判定。

    只做一件事：从本轮 coverage_report 的 by_date 里取最新的、日期 >= not_before
    的候选日，对那一天跑 evaluate_date。候选日集合与比率都来自同一份快照，不做
    二次筛选——任何被排除的基金都能在 explain_difference 里被指名。

    返回 qualified=False 时，调用方必须保持"没有有效净值日"，不得倒退到更旧日期
    （F-37）；qualified=True 时 target_date 才是可发布日期。
    """
    business_date = str(business_date)[:10]
    sd = (report or {}).get("should_disclose") or {}
    rows = [r for r in (sd.get("by_date") or [])
            if int(r.get("funds") or 0) > 0
            and (not not_before or str(r.get("date"))[:10] >= str(not_before)[:10])]
    rows.sort(key=lambda r: str(r.get("date"))[:10], reverse=True)
    out: dict[str, Any] = {
        "policy_version": POLICY_VERSION,
        "business_date": business_date,
        "not_before": not_before,
        "candidates": len(rows),
        "legacy_effective_date": sd.get("effective_date"),
        "legacy_coverage_pct": sd.get("coverage_pct"),
        "target_date": None,
        "qualified": False,
        "blocked_by": [],
    }
    if not rows:
        out["blocked_by"] = ["no_candidate_date"]
        out["reason"] = ("候选日为空：by_date 里没有 funds>0 且 >= not_before 的日期，"
                         "不是覆盖率不够，而是本轮没有任何可用日期")
        return out
    target = str(rows[0]["date"])[:10]
    out["target_date"] = target
    out["candidate_preview"] = [{"date": str(r.get("date"))[:10],
                                 "funds": int(r.get("funds") or 0),
                                 "coverage_pct": r.get("coverage_pct")}
                                for r in rows[:5]]
    try:
        res = evaluate_date(conn, cfg, target, types=types,
                           date_anomaly_pct=date_anomaly_pct,
                           date_anomaly_num=date_anomaly_num,
                           date_anomaly_den=date_anomaly_den,
                           lookback_days=lookback_days)
    except Exception as exc:                              # noqa: BLE001 - 判定失败即不放行
        out["blocked_by"] = ["evaluate_failed"]
        out["reason"] = "%s: %s" % (type(exc).__name__, exc)
        return out
    out.update({
        "qualified": bool(res.get("qualified")),
        "blocked_by": list(res.get("blocked_by") or []),
        "full_universe_size": res.get("full_universe_size"),
        "due_universe_size": res.get("due_universe_size"),
        "verified_due_covered": res.get("verified_due_covered"),
        "unknown_or_unverified_due": res.get("unknown_or_unverified_due"),
        "exact_date_coverage": res.get("exact_date_coverage"),
        "expected_disclosure_coverage": res.get("expected_disclosure_coverage"),
        "usable_nav_coverage": res.get("usable_nav_coverage"),
        "overdue_disclosure_rate": res.get("overdue_disclosure_rate"),
        "unknown_schedule_count": res.get("unknown_schedule_count"),
        "legacy_coverage_90": res.get("legacy_coverage_90"),
        "due_threshold": res.get("due_threshold"),
        "full_threshold": res.get("full_threshold"),
        "due_pass": res.get("due_pass"),
        "full_pass": res.get("full_pass"),
        "by_class": res.get("by_class"),
        "params": res.get("params"),
    })
    if not out["qualified"]:
        out["reason"] = ("双门禁未通过：到期 %s/%s、全量 %s/%s，阻断项 %s"
                         % (res.get("verified_due_covered"), res.get("due_universe_size"),
                            (res.get("exact_date_coverage") or {}).get("num"),
                            res.get("full_universe_size"),
                            ",".join(out["blocked_by"]) or "unknown"))
    return out


def explain_difference(conn, cfg, business_date: str, *, as_of: str | None = None,
                       types=None, lookback_days: int = DEFAULT_LOOKBACK_DAYS,
                       grace_days: int = DEFAULT_GRACE_DAYS,
                       new_fund_days: int = DEFAULT_NEW_FUND_DAYS,
                       overdue_window_days: int = DEFAULT_OVERDUE_WINDOW_DAYS,
                       pools: dict[str, Any] | None = None,
                       sample_n: int = 12) -> dict[str, Any]:
    """解释"全量 90% 口径"与"到期 97% 口径"的通过差异，按分组列差异清单。

    典型场景（12-03~12-09）：全量约 89% 过不了旧 90%，但到期约 98% 能过新 97%。
    差异不是"哪只基金被偷偷删了"，而是"哪些基金今天本来就不该有净值"——分组
    逐条给出只数、原因与样本代码，任何一只被排除的基金都能在这里被指名。
    """
    business_date = str(business_date)[:10]
    as_of = str(as_of or business_date)[:10]
    pools = pools or universe.build_pools(conn, cfg, business_date, types)
    rows = classify_funds(conn, cfg, business_date, as_of, types=types,
                          lookback_days=lookback_days, grace_days=grace_days,
                          new_fund_days=new_fund_days,
                          overdue_window_days=overdue_window_days, pools=pools)
    out = summarize(rows, business_date, as_of,
                    params={"lookback_days": lookback_days, "grace_days": grace_days,
                            "new_fund_days": new_fund_days})
    full = out["legacy_coverage_90"]
    due = _ratio(out["verified_due_covered"], out["due_universe_size"])
    full_pass = bool(full["pass"])
    due_pass = bool(out["due_pass"])
    if full_pass and due_pass:
        verdict = "both_pass"
    elif due_pass and not full_pass:
        verdict = "due_only_admits"
    elif full_pass and not due_pass:
        verdict = "legacy_only_admits"
    else:
        verdict = "both_fail"

    groups: dict[str, dict[str, Any]] = {}

    def put(key: str, why: str, due_den: bool, r: dict[str, Any]) -> None:
        g = groups.setdefault(key, {"group": key, "why": why,
                                    "in_due_denominator": due_den,
                                    "n": 0, "fcodes": []})
        g["n"] += 1
        if len(g["fcodes"]) < sample_n:
            g["fcodes"].append(r["fcode"])

    for r in rows:
        if not r["in_pool"]:
            put("pool_excluded_" + str(r["pool"]),
                "被应披露池排除（%s），两条口径都不计" % r["pool_reason"], False, r)
        elif r["due"] and r["nav_on_date"]:
            put("due_covered", "到期且当天有净值，到期分子与全量分子都算它", True, r)
        elif r["due"]:
            put("due_uncovered", "到期但当天没有净值：真缺口，两条口径都算未覆盖", True, r)
        elif r["schedule_class"] == LIFECYCLE_PENDING:
            put("pending_" + str(r["excluded_reason"]),
                "生命周期未到承诺时间（%s）：只进全量分母，不进到期分母"
                % r["excluded_reason"], False, r)
        elif r["schedule_class"] == WEEKLY:
            put("weekly_offcadence",
                "周更但今天不是它的披露星期几：只进全量分母，不进到期分母", False, r)
        elif r["schedule_class"] == DAILY:
            put("daily_not_due", "日更但今天非交易日：只进全量分母", False, r)
        else:
            put("other_not_due", "未计入到期分母（%s）" % (r["excluded_reason"] or "?"),
                False, r)

    return {
        "policy_version": POLICY_VERSION,
        "business_date": business_date,
        "as_of": as_of,
        "verdict": verdict,
        "legacy_gate_90": {**full, "threshold_pct": round(100.0 * LEGACY_MIN, 2),
                           "pass": full_pass},
        "due_gate_97": {**due, "threshold_pct": round(100.0 * DUE_MIN, 2),
                        "pass": due_pass},
        "full_gate_88": {"pct": out["exact_date_coverage"]["pct"],
                         "pass": out["full_pass"]},
        "groups": sorted(groups.values(), key=lambda g: (-g["n"], g["group"])),
        "due_universe_size": out["due_universe_size"],
        "full_universe_size": out["full_universe_size"],
    }