"""预期披露日历（Stage 6.1 §四）。

为什么要有它：生产 1,486 条 historical_gap 里 1,457 条相邻净值间隔 >5 天、
中位 7 天——这些基金本身就是每周披露一次，把非披露日当成"缺口"去补，
既补不上，又把覆盖率的分母算错。

本模块只做三件事，全部可影子运行（不接管 freshness / gate）：

  1) 用 as_of 之前的数据判定每只基金的披露节奏
     （daily / weekly / irregular / lifecycle_pending / unknown_schedule）；
  2) 给出"该基金在某个日期是否本来就该有净值"，据此把缺口分成
     due / not_due / not_expected；
  3) 算五个覆盖率口径，供 freshness / gate 的影子对照。

PIT 约束（硬性）：分类只允许使用 nav_date <= as_of 的净值。任何"用未来净值
推断历史应披露日"的写法都是错的（与第四阶段 F-08 同类）。历史频率也必须按
当时可获得的数据推断——evaluate(..., as_of=X) 只喂 X 之前的数据。

口径定义（避免自证循环）：
  exact_date_coverage         as_of 当天有净值的基金 / 应披露池
  expected_disclosure_coverage as_of 当天按日历应有净值的基金中，当天确有的比例
                              （分母只含 daily 的交易日与 weekly 的固定星期几；
                               irregular / unknown 不进分母，单独报数）
  usable_nav_coverage         最近一次净值落在自身节奏容忍窗口内的基金 / 应披露池
  overdue_disclosure_rate     近 30 个自然日内有"应披露日"的基金中，最近一次净值
                              仍早于最后一个应披露日的比例
  unknown_schedule_count      历史不足、无法判定节奏的基金数（仍留在覆盖率分母里）

边界（刻意保守）：
  * 只有 daily / weekly 两类能判 not_expected；irregular 与 unknown_schedule
    一律按 due 处理（宁可多试一次，也不把真缺口标成"不该披露"）。
  * weekly 的 not_expected 要求缺口日与该基金的历史披露星期几不符（±1 天仍算 due），
    避免把真实延迟当成节奏。
"""
from __future__ import annotations

import statistics
from collections import Counter
from datetime import date, timedelta
from typing import Any, Iterable

DAILY = "daily"
WEEKLY = "weekly"
IRREGULAR = "irregular"
LIFECYCLE_PENDING = "lifecycle_pending"
UNKNOWN_SCHEDULE = "unknown_schedule"

CLASSES = (DAILY, WEEKLY, IRREGULAR, LIFECYCLE_PENDING, UNKNOWN_SCHEDULE)

DEFAULT_LOOKBACK_DAYS = 180
DEFAULT_GRACE_DAYS = 90
DEFAULT_NEW_FUND_DAYS = 30
DEFAULT_MIN_OBS = 5
DEFAULT_OVERDUE_WINDOW_DAYS = 30
TOLERANCE_TD = {DAILY: 3, WEEKLY: 10, IRREGULAR: 45}


def _d(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def weekdays_between(start: date, end: date) -> int:
    """(start, end] 区间内的工作日数。end <= start 返回 0。

    只做周一至周五，不含中国节假日——节假日会让 gap 变大，但分类用的是中位数
    与占比，少量节假日不会翻转 daily/weekly 的判定；这里宁可低估间隔，也不引入
    一张需要常年维护的节假日表（那是另一件事）。
    """
    if end <= start:
        return 0
    days = (end - start).days
    full, rest = divmod(days, 7)
    n = full * 5
    wd = start.weekday()
    for i in range(rest):
        if (wd + 1 + i) % 7 < 5:
            n += 1
    return n


def next_weekday(day: date) -> date:
    cur = day + timedelta(days=1)
    while cur.weekday() >= 5:
        cur += timedelta(days=1)
    return cur


def _gaps(dates: list[date]) -> tuple[list[int], list[int]]:
    td, nat = [], []
    for a, b in zip(dates, dates[1:]):
        td.append(weekdays_between(a, b))
        nat.append((b - a).days)
    return td, nat


def classify(dates: Iterable[Any], as_of: Any, *, active: bool = True,
             estab: Any = None, first_seen: Any = None,
             grace_days: int = DEFAULT_GRACE_DAYS,
             new_fund_days: int = DEFAULT_NEW_FUND_DAYS,
             min_obs: int = DEFAULT_MIN_OBS) -> dict[str, Any]:
    """按 as_of 之前（含）的净值日期判定披露节奏。返回分类与判据。"""
    as_of_d = _d(as_of)
    ds = sorted({d for d in (_d(x) for x in dates) if d and as_of_d and d <= as_of_d})
    n = len(ds)
    estab_d, seen_d = _d(estab), _d(first_seen)
    out: dict[str, Any] = {"schedule_class": UNKNOWN_SCHEDULE, "obs": n,
                           "reason": "", "median_gap_td": None,
                           "median_gap_natural": None, "share_le3_td": None,
                           "share_4_7_td": None, "last_nav_date": None,
                           "cadence_weekday": None}
    if ds:
        out["last_nav_date"] = ds[-1].isoformat()
    if not active:
        out.update(schedule_class=LIFECYCLE_PENDING, reason="not_active")
        return out
    if n < min_obs:
        if estab_d and as_of_d and (as_of_d - estab_d).days <= grace_days:
            out.update(schedule_class=LIFECYCLE_PENDING, reason="within_grace")
        elif seen_d and as_of_d and (as_of_d - seen_d).days <= new_fund_days:
            out.update(schedule_class=LIFECYCLE_PENDING, reason="newly_discovered")
        else:
            out.update(reason="insufficient_history")
        return out
    td, nat = _gaps(ds)
    med_td = statistics.median(td)
    med_nat = statistics.median(nat)
    share_le3 = sum(1 for g in td if g <= 3) / len(td)
    share_4_7 = sum(1 for g in td if 4 <= g <= 7) / len(td)
    # 近期口径（最近 20 个间隔）：披露节奏会变——生产里 003450/006750/007516 等
    # 长期日更、最近三周改成每周二披露，用 180 天中位数会把它们误判成 daily，
    # 于是"每个非周二"都成了缺口。分类以近期为主，全窗口只作兜底与佐证。
    recent = ds[-21:]
    td_r, _ = _gaps(recent)
    med_r = statistics.median(td_r) if td_r else med_td
    share_le3_r = (sum(1 for g in td_r if g <= 3) / len(td_r)) if td_r else share_le3
    share_4_7_r = (sum(1 for g in td_r if 4 <= g <= 7) / len(td_r)) if td_r else share_4_7
    out.update(median_gap_td=med_td, median_gap_natural=med_nat,
               share_le3_td=round(share_le3, 4),
               share_4_7_td=round(share_4_7, 4),
               recent_median_gap_td=med_r,
               recent_share_4_7_td=round(share_4_7_r, 4))
    # 近期换挡：末尾连续两个间隔都在 4–7 个交易日，说明已改周更（生产 003450：
    # 11-20 之后 11-24/12-01/12-08，末尾两个间隔各 5 个交易日）。日更基金遇到
    # 长假只会出现单个长间隔，末尾连续两个不会成立。
    trailing = td[-6:]
    run = 0
    for g in reversed(trailing):
        if 4 <= g <= 7:
            run += 1
        else:
            break
    out["trailing_weekly_run"] = run
    # 换挡期的星期证据只看"末尾这几次披露"：长期日更的尾巴会把最近 26 次的
    # 星期众数稀释掉（26 次里每个工作日各占 5 次，凑不到半数），于是真正的
    # 换挡被误判成 daily。末尾 run+1 次落在同一星期几，才是换挡的硬证据。
    trailing_wd = None
    if run >= 2:
        # 只看这些周更间隔的"落点"（最后 run 次披露）：起点那次仍属日更尾巴，
        # 它的星期几与换挡无关，混进来会把换挡判回 daily。
        tail = ds[-run:] if run >= 2 else []
        if len(tail) >= 2 and len({d.weekday() for d in tail}) == 1:
            trailing_wd = tail[-1].weekday()
        else:
            trailing_wd = cadence_weekday(ds)
    if run >= 2 and trailing_wd is not None:
        # 只有"末尾连续两个 4–7 日间隔 + 存在稳定星期几"才认周更；
        # 没有稳定星期几的，只是不规律披露，按 daily/irregular 继续要求，
        # 免得把真实缺口用"周更"名义标成 not_expected。
        reason = "recent_weekly_regime"
        if med_td <= 3:
            reason = "regime_shift_to_weekly"
        out.update(schedule_class=WEEKLY, reason=reason,
                   cadence_weekday=trailing_wd,
                   cadence_days=sorted({d.weekday() for d in ds[-26:]}))
        return out
    if n >= 20 and med_r <= 1.5 and share_le3_r >= 0.8:
        out.update(schedule_class=DAILY, reason="consecutive_trading_days")
    elif med_r <= 3 and share_le3_r >= 0.6:
        # 密集但不完全连续（偶尔缺一天）：仍按 daily 要求，缺口该补。
        out.update(schedule_class=DAILY, reason="dense_but_not_consecutive")
    elif 4 <= med_r <= 6 and share_4_7_r >= 0.6:
        reason = "weekly_cadence"
        if med_td <= 3:
            reason = "regime_shift_to_weekly"     # 长期日更、近期转周更
        out.update(schedule_class=WEEKLY, reason=reason)
    elif 4 <= med_td <= 6 and share_4_7 >= 0.7:
        out.update(schedule_class=WEEKLY, reason="weekly_from_long_history")
    else:
        out.update(schedule_class=IRREGULAR, reason="no_stable_cadence")
    if out["schedule_class"] in (DAILY, WEEKLY):
        wd = cadence_weekday(ds)
        out["cadence_weekday"] = wd
        # 实际出现过的星期几（最近 26 次）：用于判断"这一天本来会不会有净值"。
        # 不用固定的 ±1 容差——容差会把周五披露的基金在周四的缺口也算成 due，
        # 生产里 289 条 historical_gap 就是这么来的。
        out["cadence_days"] = sorted({d.weekday() for d in ds[-26:]})
    return out


def cadence_weekday(dates: Iterable[Any], last_n: int = 26) -> int | None:
    """最近若干次披露落在星期几（0=周一）。用于 weekly 的日历预测。"""
    ds = sorted(d for d in (_d(x) for x in dates) if d)[-last_n:]
    if not ds:
        return None
    wd, count = Counter(d.weekday() for d in ds).most_common(1)[0]
    return int(wd) if count >= max(3, len(ds) // 2) else None


def expected_on(schedule_class: str, day: Any, cadence_wd: int | None) -> bool:
    """该基金在 day 这天按日历是否应有净值。"""
    d0 = _d(day)
    if not d0:
        return False
    if schedule_class == DAILY:
        return d0.weekday() < 5
    if schedule_class == WEEKLY and cadence_wd is not None:
        return d0.weekday() == int(cadence_wd)
    return False


def expected_next(schedule_class: str, last_nav: Any,
                  median_gap_natural: float | None = None,
                  cadence_wd: int | None = None) -> date | None:
    """下一次应披露日（仅 daily/weekly 有确定日历）。"""
    last = _d(last_nav)
    if not last:
        return None
    if schedule_class == DAILY:
        return next_weekday(last)
    if schedule_class == WEEKLY and cadence_wd is not None:
        cur = last + timedelta(days=1)
        for _ in range(8):
            if cur.weekday() == int(cadence_wd):
                return cur
            cur += timedelta(days=1)
        return None
    if schedule_class == IRREGULAR and median_gap_natural:
        nxt = last + timedelta(days=int(round(median_gap_natural)))
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
        return nxt
    return None


def gap_state(schedule_class: str, gap_date: Any, last_nav: Any,
              expected: date | None, as_of: Any,
              median_gap_natural: float | None = None,
              cadence_wd: int | None = None,
              reason: str | None = None,
              dates: Iterable[Any] | None = None) -> str:
    """缺口状态：due / not_due / not_expected。

    due           应当尝试回补（默认；无法证明"不该披露"的一律 due）
    not_due       还没到应披露时间（缺口日晚于 as_of，或基金仍在宽限期）
    not_expected  该基金按自身披露轨迹本来就不在这个日期披露（仅 daily/weekly 可判）

    weekly 的判据不用"星期几集合"，而是看缺口日前后两次真实披露的跨度：
    前后两次披露相隔 >= 4 个交易日，说明中间那几天是基金主动跳过的披露日；
    这种判据对"日更转周更"的基金也成立（生产里 003450 就是 11 月底从日更改周更）。
    """
    gd, last, asof = _d(gap_date), _d(last_nav), _d(as_of)
    if not gd or not asof:
        return "due"
    if gd > asof:
        return "not_due"
    if schedule_class == DAILY:
        return "due" if gd.weekday() < 5 else "not_expected"
    if schedule_class == WEEKLY:
        ds = sorted(d for d in (_d(x) for x in (dates or [])) if d and d <= asof)
        prev = max((d for d in ds if d < gd), default=None)
        nxt = min((d for d in ds if d > gd), default=None)
        if prev and nxt and weekdays_between(prev, nxt) >= 4:
            return "not_expected"
        if prev and not nxt and expected and gd < expected:
            return "not_due"
        return "due"
    if schedule_class == LIFECYCLE_PENDING:
        # 已清盘/合并 → 永远不会有净值，缺口不该再试；
        # 宽限期/新发现 → 只是还没到时间。
        return "not_expected" if reason == "not_active" else "not_due"
    return "due"


def tolerance_td(schedule_class: str) -> int:
    return int(TOLERANCE_TD.get(schedule_class, 45))


def load_histories(conn, codes: Iterable[str], as_of: Any,
                   lookback_days: int = DEFAULT_LOOKBACK_DAYS) -> dict[str, list[str]]:
    """读 as_of 之前的净值日期（PIT：绝不读 as_of 之后的行）。"""
    asof = _d(as_of)
    if not asof:
        return {}
    start = (asof - timedelta(days=int(lookback_days))).isoformat()
    out: dict[str, list[str]] = {}
    codes = [str(c) for c in codes]
    for i in range(0, len(codes), 400):
        chunk = codes[i:i + 400]
        marks = ",".join("?" * len(chunk))
        rows = conn.execute(
            "SELECT fcode, nav_date FROM fund_nav_daily"
            " WHERE nav_date<=? AND nav_date>=? AND unit_nav IS NOT NULL"
            " AND fcode IN (%s) ORDER BY fcode, nav_date" % marks,
            (asof.isoformat(), start, *chunk)).fetchall()
        for fcode, day in rows:
            out.setdefault(str(fcode), []).append(str(day)[:10])
    return out


def load_meta(conn, codes: Iterable[str]) -> dict[str, dict[str, Any]]:
    codes = [str(c) for c in codes]
    out: dict[str, dict[str, Any]] = {}
    for i in range(0, len(codes), 400):
        chunk = codes[i:i + 400]
        marks = ",".join("?" * len(chunk))
        # F-83：成立日不能只看 fund.estab_date。生产里 238 只成立日只存在于
        # src_jbgk_profile（季度快照），fund 表为 NULL，于是 estab+90 天宽限
        # 完全失效，这批基金被当成"无成立日"直接计到期缺口。
        # 用供应商披露的成立日兜底，并在 estab_source 里标明来源。
        has_jbgk = bool(conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='src_jbgk_profile'"
        ).fetchone())
        rows = conn.execute(
            "SELECT fcode, estab_date, first_seen_date, fund_status, type_text"
            " FROM fund WHERE fcode IN (%s)" % marks, tuple(chunk)).fetchall()
        funded = {str(r["fcode"]) for r in rows}
        jbgk: dict[str, str] = {}
        if has_jbgk:
            for r in conn.execute(
                    "SELECT code, estab_date FROM src_jbgk_profile"
                    " WHERE business_date=("
                    "   SELECT MAX(business_date) FROM src_jbgk_profile)"
                    " AND estab_date IS NOT NULL AND code IN (%s)" % marks, tuple(chunk)):
                jbgk[str(r["code"])] = str(r["estab_date"])[:10]
        for r in rows:
            code = str(r["fcode"])
            estab = str(r["estab_date"])[:10] if r["estab_date"] else None
            source = "fund" if estab else None
            if not estab and jbgk.get(code):
                estab, source = jbgk[code], "src_jbgk_profile"
            out[code] = {"estab_date": estab,
                         "estab_source": source,
                         "first_seen_date": r["first_seen_date"],
                         "fund_status": r["fund_status"],
                         "type_text": r["type_text"]}
    return out


def evaluate(conn, cfg, business_date: str, *, as_of: str | None = None,
             types=None, lookback_days: int = DEFAULT_LOOKBACK_DAYS,
             grace_days: int = DEFAULT_GRACE_DAYS,
             overdue_window_days: int = DEFAULT_OVERDUE_WINDOW_DAYS) -> dict[str, Any]:
    """对当前应披露池算五口径覆盖率与缺口状态分布（影子，不写库）。"""
    from . import universe as universe_mod

    as_of = str(as_of or business_date)[:10]
    pools = universe_mod.build_pools(conn, cfg, business_date, types)
    members = [m for m in pools["members"] if m.get("included")]
    codes = [m["fcode"] for m in members]
    hist = load_histories(conn, codes, as_of, lookback_days)
    meta = load_meta(conn, codes)

    rows: list[dict[str, Any]] = []
    for code in codes:
        m = meta.get(code) or {}
        active = str(m.get("fund_status") or "active") == "active"
        cls = classify(hist.get(code, []), as_of, active=active,
                       estab=m.get("estab_date"), first_seen=m.get("first_seen_date"),
                       grace_days=grace_days)
        rows.append({"fcode": code, **cls,
                     "nav_on_as_of": bool(hist.get(code) and hist[code][-1] == as_of)})

    by_class: dict[str, int] = {c: 0 for c in CLASSES}
    for r in rows:
        by_class[r["schedule_class"]] = by_class.get(r["schedule_class"], 0) + 1

    asof_d = _d(as_of)

    def _td_since(day: str | None) -> int | None:
        d0 = _d(day)
        return weekdays_between(d0, asof_d) if d0 and asof_d else None

    usable = unknown_usable = exact = 0
    exp_den = exp_hit = 0
    overdue_den = overdue_num = 0
    class_rows: dict[str, dict[str, int]] = {c: {"n": 0, "nav_on_as_of": 0,
                                                "expected_on_as_of": 0,
                                                "overdue": 0, "usable": 0}
                                             for c in CLASSES}
    win_start = (asof_d - timedelta(days=overdue_window_days)) if asof_d else None
    for r in rows:
        cls = r["schedule_class"]
        cr = class_rows[cls]
        cr["n"] += 1
        if r["nav_on_as_of"]:
            exact += 1
            cr["nav_on_as_of"] += 1
        td_since = _td_since(r["last_nav_date"])
        if td_since is not None and td_since <= tolerance_td(cls):
            usable += 1
            cr["usable"] += 1
            if cls == UNKNOWN_SCHEDULE:
                unknown_usable += 1
        if expected_on(cls, as_of, r.get("cadence_weekday")):
            cr["expected_on_as_of"] += 1
            exp_den += 1
            if r["nav_on_as_of"]:
                exp_hit += 1
        # 逾期：窗口内最后一个"应披露日"晚于最近一次净值
        if win_start and cls in (DAILY, WEEKLY) and r["last_nav_date"]:
            last = _d(r["last_nav_date"])
            latest = None
            cur = asof_d
            while cur >= win_start:
                if expected_on(cls, cur, r.get("cadence_weekday")):
                    latest = cur
                    break
                cur -= timedelta(days=1)
            if latest is not None and last is not None:
                overdue_den += 1
                if last < latest:
                    overdue_num += 1
                    cr["overdue"] += 1

    den = len(codes)
    pct = (lambda a, b: round(100.0 * a / b, 2) if b else None)

    start_nat = (asof_d - timedelta(days=60)) if asof_d else None
    window = {"lookback_days": lookback_days,
              "sixty_natural_days_start": start_nat.isoformat() if start_nat else None,
              "sixty_natural_days_trading": weekdays_between(start_nat, asof_d) if start_nat else None,
              "overdue_window_days": overdue_window_days}

    weekly = [r for r in rows if r["schedule_class"] == WEEKLY]
    weekly_just = {
        "n": len(weekly),
        "median_obs": statistics.median([r["obs"] for r in weekly]) if weekly else None,
        "median_gap_natural": statistics.median(
            [r["median_gap_natural"] for r in weekly if r["median_gap_natural"]]) if weekly else None,
        "share_4_7_td_median": statistics.median(
            [r["share_4_7_td"] for r in weekly if r["share_4_7_td"] is not None]) if weekly else None,
        "share_4_7_td_min": min([r["share_4_7_td"] for r in weekly if r["share_4_7_td"] is not None]) if weekly else None,
        "obs_10_29": sum(1 for r in weekly if 10 <= r["obs"] <= 29),
        "cadence_weekday_top": Counter(r["cadence_weekday"] for r in weekly).most_common(3),
    }

    return {
        "business_date": business_date,
        "as_of": as_of,
        "pool": {"name": "should_disclose", "size": den,
                 "screening": pools.get("screening_size"),
                 "monitor": pools.get("monitor_size")},
        "window": window,
        "classes": by_class,
        "class_detail": [{"class": c, **class_rows[c]} for c in CLASSES],
        "coverage": {
            "exact_date": {"num": exact, "den": den, "pct": pct(exact, den)},
            "expected_disclosure": {"num": exp_hit, "den": exp_den, "pct": pct(exp_hit, exp_den)},
            "usable_nav": {"num": usable, "den": den, "pct": pct(usable, den)},
            "overdue_disclosure_rate": {"num": overdue_num, "den": overdue_den,
                                        "pct": pct(overdue_num, overdue_den)},
            "unknown_schedule_count": by_class.get(UNKNOWN_SCHEDULE, 0),
            "unknown_schedule_usable": unknown_usable,
        },
        "weekly_justification": weekly_just,
        "samples": rows[:5],
    }
