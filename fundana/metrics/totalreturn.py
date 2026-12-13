"""事件驱动总收益（Stage 6.14 §4）：把真实公司行为事件接进收益还原链。

现状问题（Stage 6.13 已取证）：生产链路 `metrics/window.py` 判定分红靠启发式
"Δ累计 − Δ单位 > 1e-4"，事件表 `fund_corporate_action` 完全不参与；结果是

* 事件已知的日子仍可能被判成"未证实"，或被 `reconstruct_return` 用近似公式还原；
* 拆分/折算日只能靠"单位与累计同比例跳变"识别，比例不像标准因子时记 0 收益；
* 事后无法回答"这笔收益到底是按事件、按日增长率还是按价格算出来的"。

本模块是候选生产实现（shadow 阶段）：
1. 事件优先：除息日/拆分日一律用 `(nav_t × split + D) / nav_{t-1} − 1`；
2. 无事件时退回供应商日增长率（与既有生产口径一致）；
3. 再退回累计净值差、最后退回纯价格收益，并把每笔收益的依据逐日记账。

刻意保持"每笔收益带依据"，这样报告可以给出 basis 分布，而不是一句"已修复"。
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from . import risk, window as window_mod

MODES = ("daily_growth", "event", "accum", "price")

# 依据优先级（event 模式）：真实事件 > 供应商日增长率 > 累计净值差 > 价格收益。
BASIS_EVENT = "event"
BASIS_GROWTH = "daily_growth"
BASIS_ACCUM = "accum_delta"
BASIS_PRICE = "price"
BASIS_PRICE_LEVEL = "price_level"          # 已排除可识别分配后的净值水平比
BASIS_GROWTH_UNVERIFIED = "daily_growth_unverified"   # 无累计值可比对时的增长率
BASIS_PRICE_ANOMALY = "price_level_accum_anomaly"      # 累计口径自相矛盾（如 1.1505→0.1279），退回净值比并留痕

# 只把"事件已登记"的日子当事件；事件表之外的跳变仍然要靠调用方看 basis 分布。
EVENT_TOL = 1e-9


@dataclass
class ReturnSeries:
    fcode: str
    days: list[str] = field(default_factory=list)        # 每笔收益对应的观测日
    returns: list[float] = field(default_factory=list)
    basis: list[str] = field(default_factory=list)       # 与 returns 等长
    events_seen: int = 0                                 # 区间内事件条数
    events_applied: int = 0                              # 真正进入收益的事件条数
    events_orphan: int = 0                               # 有事件但当日无净值/无前值
    dropped: int = 0                                     # 缺价被丢弃的观测
    start: str | None = None
    end: str | None = None

    @property
    def n(self) -> int:
        return len(self.returns)

    @property
    def span_days(self) -> int:
        if not self.days or not self.start:
            return 0
        return (date.fromisoformat(self.days[-1]) - date.fromisoformat(self.start)).days

    def basis_counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for b in self.basis:
            out[b] = out.get(b, 0) + 1
        return out


def _f(value: Any) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v


# unit/acc 中位比在此区间外才当"累计净值是缩放副本"。区间不能收得太窄：分红长年累积的
# 债券基金 acc 可以是 unit 的 1.7 倍（519161 median 0.59），累计净值是独立序列，把它当缩放
# 副本会把这些真实分红全部丢掉，365d 收益从 −12.18% 变成 −10.83%（错得比不修还隐蔽）。
NAV_SCALE_LO = 0.45
NAV_SCALE_HI = 2.2


def nav_scale(conn: sqlite3.Connection, fcode: str, n: int = 60) -> float | None:
    """unit_nav / acc_nav 的中位比值：≈1 表示累计净值是独立序列，≈0.01/0.1 表示是缩放副本。"""
    try:
        rows = conn.execute(
            "SELECT unit_nav, acc_nav FROM fund_nav_daily WHERE fcode=?"
            " AND unit_nav>0 AND acc_nav>0 ORDER BY nav_date DESC LIMIT ?",
            (fcode, n)).fetchall()
    except sqlite3.Error:
        return None
    vals = sorted(float(r["unit_nav"]) / float(r["acc_nav"]) for r in rows
                  if r["acc_nav"])
    return round(vals[len(vals) // 2], 4) if vals else None


def _derived_dividend_confirmed(conn: sqlite3.Connection, fcode: str, ex_date: str,
                                div: float,
                                cache: dict[str, list[tuple[str, float, float]]] | None = None,
                                ) -> bool:
    """派生分红是否被累计净值恒等式证实：Δacc − Δunit ≈ 分红。

    累计净值 = 单位净值 + 累计分配，所以同一观测区间内
    `(acc_t − acc_prev) − (unit_t − unit_prev)` 就是这段时间派出去的现金。用它核对派生
    金额，等于让数据自己作证，而不是相信"累计和单位差了一点就是分红"的启发式。

    观测可能不是每日的（周更基金跨 7 天），但恒等式与市场涨跌无关，跨多天同样成立。
    """
    if div <= 0:
        return False
    rows = cache.get(fcode) if cache is not None else None
    if rows is None:
        try:
            got = conn.execute(
                "SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily"
                " WHERE fcode=? AND unit_nav>0 AND acc_nav>0 ORDER BY nav_date",
                (fcode,)).fetchall()
        except sqlite3.Error:
            return False
        rows = [(str(r["nav_date"]), float(r["unit_nav"]), float(r["acc_nav"]))
                for r in got]
        if cache is not None:
            cache[fcode] = rows
    prev = cur = None
    for d, u, a in rows:
        if d < ex_date:
            prev = (d, u, a)
        elif d >= ex_date:
            cur = (d, u, a)
            break
    if prev is None or cur is None:
        return False
    identity = (cur[2] - prev[2]) - (cur[1] - prev[1])
    return abs(identity - div) <= max(0.0005, 0.02 * div)


def load_events(conn: sqlite3.Connection, fcode: str, start: str, end: str,
                meta: dict[str, int] | None = None
                ) -> dict[str, tuple[float, float]]:
    """取区间内可用于收益还原的公司行为：{除息日: (每份现金分红, 份额倍数)}。

    同一天多条事件合并（多次分红相加、拆分取乘积）；没有事件表时返回空字典，
    调用方自然退回启发式路径，不因缺表而崩。

    **两道交付闸（F-94 Stage 6.17 影子对照的结论，不是防御性编程）**

    1. 缩放报价基金（median unit/acc 明显偏离 1）：累计净值是单位净值的缩放副本，
       `Δacc − Δnav` 等于 `(scale−1)·Δnav`，每次下跌都会推出一笔"分红"。全库
       14,469 条派生分红中 14,236 条（98.4%）落在 53 只这类基金上，逐条加回会让
       511380 的 365d 收益从 −10.18% 虚增到 +102.61%。这类基金的现金分红一律不采信
       （拆分/折算仍可用，份额倍数正是从单位净值跳变算出来的）。
    2. 同日 split + dividend：派现会把单位净值砸下去，解析器再用"净值跳变、累计不动"
       反推出一个假拆分（005817 2024-01-16 的因子 1.0987 恰好等于 0.1/1.112），两者
       叠加会把真实收益放大一个数量级（真实 +0.0090% → +8.99%）。因此同日有现金分红时，
       **派生**拆分一律不采信（厂商公告的拆分仍然保留），并在 `meta` 里留痕。

    `meta` 若给出，会累加被闸掉的事件条数，供调用方写进 undefined_reasons。
    """
    has = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                       " AND name='fund_corporate_action'").fetchone()
    if not has:
        return {}
    scale = nav_scale(conn, fcode)
    scaled = scale is not None and not (NAV_SCALE_LO <= scale <= NAV_SCALE_HI)
    raw: dict[str, list[tuple[str, float, float, str]]] = {}
    # verification_status 是迁移 0066 加的列；极简测试桩与 0066 之前的库没有它，
    # 此时把状态当空串处理（=来源未知），派生/公告拆分的区分退化为"同日分红优先"仍然成立。
    try:
        _cols = {row[1] for row in conn.execute(
            "PRAGMA table_info(fund_corporate_action)")}
    except Exception:                                     # noqa: BLE001
        _cols = set()
    _has_status = "verification_status" in _cols
    _sql = ("SELECT event_type, ex_date, cash_per_unit, split_factor"
            + (", verification_status" if _has_status else "")
            + " FROM fund_corporate_action WHERE fcode=? AND ex_date>=? AND ex_date<=?")
    for r in conn.execute(_sql, (fcode, start, end)):
        raw.setdefault(str(r["ex_date"]), []).append(
            (str(r["event_type"]), float(r["cash_per_unit"] or 0.0),
             float(r["split_factor"] or 1.0),
             str(r["verification_status"] or "") if _has_status else ""))
    out: dict[str, tuple[float, float]] = {}
    _nav_cache: dict[str, list[tuple[str, float, float]]] = {}
    for day, items in raw.items():
        div = sum(d for t, d, _s, _st in items if t == "dividend" and d)
        split = 1.0
        derived_split = False
        for t, _d, s, st in items:
            if t in ("split", "convert") and s:
                split *= s
                if st == "DERIVED_SERIES":
                    derived_split = True
        # 只有明确标成派生（DERIVED_SERIES）的分红才需要恒等式复核；0066 之前的库/极简
        # 测试桩没有状态列，此时按"来源未知"处理，保持既有行为而不是一律否定。
        derived_div = div > 0 and all(
            st == "DERIVED_SERIES"
            for t, d, _s, st in items if t == "dividend" and d)
        if derived_div and not _derived_dividend_confirmed(
                conn, fcode, day, div, cache=_nav_cache):
            # 派生分红是"累计净值差 − 单位净值差"反推出来的，只是候选不是事实：009605 的
            # 2026-11-30 被派生出 0.0373，但当天 unit 1.0892→1.0888、acc 1.2846→1.2842
            # 同幅下跌，累计恒等式算出 0，根本没有分配；采信它等于凭空加 3.53pp。
            # 反过来 519161 的 2026-07-10 派生 0.054 与恒等式完全吻合（acc 1.7589→1.7417、
            # unit 1.1437→1.0725），丢了会把 −1.50% 算成 0.00%。
            # 判据就是累计净值恒等式：Δacc − Δunit ≈ 分红。
            if meta is not None:
                meta["ignored_derived_dividends"] = \
                    meta.get("ignored_derived_dividends", 0) + 1
            div = 0.0
        if div > 0 and scaled:
            if meta is not None:
                meta["ignored_scaled_dividends"] = \
                    meta.get("ignored_scaled_dividends", 0) + 1
            div = 0.0
        elif div > 0 and derived_split:
            # 同日"分红 + 派生拆分"几乎总是同一处价格下跌被读成两件事：派现会把单位净值
            # 砸下去，解析器再用"净值跳变、累计不动"反推出一个假拆分（005817 的
            # 2024-01-16 因子 1.0987 正好等于 0.1/1.112）。以现金分红为准，丢掉派生拆分。
            split = 1.0
            for t, _d, s, st in items:
                if t in ("split", "convert") and s and st != "DERIVED_SERIES":
                    split *= s
            if meta is not None:
                meta["ignored_derived_splits"] = \
                    meta.get("ignored_derived_splits", 0) + 1
        out[day] = (div, split)
    return {k: v for k, v in out.items() if v[0] > 0 or abs(v[1] - 1.0) > EVENT_TOL}


def load_rows(conn: sqlite3.Connection, fcode: str, start: str, end: str
              ) -> list[window_mod.NavRow]:
    """读原始净值。未证实行（flat_unproven / unproven_no_reference）不参与计算。

    与 engine.load_series 同一口径，但这里不按 as_of 截断而是按 [start, end] 切片，
    供区间实验与 shadow 计算复用。
    """
    sql = ("SELECT nav_date, unit_nav, acc_nav, growth_pct FROM fund_nav_daily"
           " WHERE fcode=? AND nav_date>=? AND nav_date<=?")
    if _has_evidence_col(conn):
        sql += (" AND COALESCE(date_evidence,'') NOT IN"
                " ('flat_unproven','unproven_no_reference')")
    rows = conn.execute(sql + " ORDER BY nav_date", (fcode, start, end)).fetchall()
    return [window_mod.NavRow(str(r["nav_date"]), _f(r["unit_nav"]),
                              _f(r["acc_nav"]), _f(r["growth_pct"])) for r in rows]


def _has_evidence_col(conn: sqlite3.Connection) -> bool:
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(fund_nav_daily)")}
    except sqlite3.Error:
        return False
    return "date_evidence" in cols


def _leg(cur: window_mod.NavRow, prev: window_mod.NavRow,
         div: float, split: float) -> tuple[float, str] | None:
    """单笔收益：返回 (收益, 依据)，无法计算时返回 None。

    优先级（Stage 6.14 §4 实测后重排，顺序本身是结论）：

    1. **已登记事件** —— 除息/拆分用真实金额与份额倍数，唯一能复现经济收益的口径。
    2. **累计口径显示有分配** —— `|Δ累计 − Δ单位| > 1e-4` 时单位净值下降不是亏损，
       用 `Δ累计 / 前收单位净值`；这一步替掉了"growth 说了算"。
    3. **供应商日增长率** —— 仅当它与净值比一致（≤0.2pp）才采用。定开/持有期基金
       在两次开放之间的 `growth_pct` 常写 0.0（2026-10-16 起 000583 连续多日
       growth=0 而净值实际 ±4~6%），直接采信会把真实波动抹平。
    4. **无累计值时的增长率** —— 记为 `daily_growth_unverified`，让报告能看见。
    5. **净值水平比** —— 最后的兜底，basis=`price_level`（不是"价格收益"，因为
       此时已排除可识别的分配）。
    """
    if cur.unit_nav is None or cur.unit_nav <= 0 or prev.unit_nav is None or prev.unit_nav <= 0:
        return None
    if div > 0 or abs(split - 1.0) > EVENT_TOL:
        # 经济收益：拆分后持有 s 份、每份现金 D
        return (cur.unit_nav * split + div) / prev.unit_nav - 1.0, BASIS_EVENT
    nav_ratio = cur.unit_nav / prev.unit_nav - 1.0
    growth = cur.growth_pct / 100.0 if cur.growth_pct is not None else None
    if growth is not None and abs(growth) < 1e-9 and abs(nav_ratio) > 1e-6:
        # 供应商对周频/定开基金常把 growth_pct 写成 0.0（008012 全年 52 行全 0，
        # 而每周净值实际 +0.09%）。0.0 在这里是"缺失"，不是"没涨"，否则整年收益被抹平。
        growth = None
    if cur.acc_nav is not None and prev.acc_nav is not None:
        d_acc = cur.acc_nav - prev.acc_nav
        d_nav = cur.unit_nav - prev.unit_nav
        if abs(d_acc - d_nav) > 1e-4:
            # 分配只会把累计净值抬高：Δ累计 必须为正且不超过前收单位净值的一半。
            # 007488 的 2026-06-30 累计净值 1.1505→0.1279（供应商重置）会算出 −100%，
            # 这类"累计口径自相矛盾"的日子退回净值比并打标，不许污染整段收益。
            if 0.0 < d_acc <= 0.5 * prev.unit_nav:
                return d_acc / prev.unit_nav, BASIS_ACCUM
            return nav_ratio, BASIS_PRICE_ANOMALY
        if growth is not None and abs(growth - nav_ratio) <= 0.002:
            return growth, BASIS_GROWTH
        return nav_ratio, BASIS_PRICE_LEVEL
    if growth is not None:
        return growth, BASIS_GROWTH_UNVERIFIED
    return nav_ratio, BASIS_PRICE_LEVEL


def build_returns(conn: sqlite3.Connection, fcode: str, *, as_of: str,
                  period_days: int = 365, mode: str = "event") -> ReturnSeries:
    """按指定口径构造区间收益序列。

    mode:
      * `event`（候选生产口径）：事件（按区间归属）> 累计差 > 一致的增长率 > 净值水平
      * `daily_growth`：只看日增长率，缺失才退累计差/价格（贴近当前生产）
      * `accum`：只看累计净值差，缺失才退价格
      * `price`：纯单位净值收益（不含分红，作为下界参照）
    """
    if mode not in MODES:
        raise ValueError("unknown mode: %s" % mode)
    end = as_of
    start = (date.fromisoformat(as_of) - timedelta(days=period_days)).isoformat()
    rows = load_rows(conn, fcode, start, end)
    events = load_events(conn, fcode, start, end) if mode == "event" else {}
    out = ReturnSeries(fcode=fcode, events_seen=len(events))
    if not rows:
        return out
    out.start = rows[0].nav_date
    out.end = rows[-1].nav_date
    used_event_days: set[str] = set()
    ev_days = sorted(events)
    for i in range(1, len(rows)):
        prev, cur = rows[i - 1], rows[i]
        if cur.unit_nav is None:
            out.dropped += 1
            continue
        if prev.unit_nav is None:
            continue
        # 事件按"落在 (prev, cur] 区间"归属。周频/定开基金的除息日几乎不可能是观测日，
        # 只按 cur.nav_date 精确匹配会把 008012 这类周更基金的分红全部丢掉（orphan）。
        div, split = 0.0, 1.0
        if ev_days:
            for day in ev_days:
                if prev.nav_date < day <= cur.nav_date:
                    d, s = events[day]
                    div += d
                    split *= s
                    used_event_days.add(day)
        if mode == "price":
            got = (cur.unit_nav / prev.unit_nav - 1.0, BASIS_PRICE)
        elif mode == "accum":
            got = ((cur.acc_nav - prev.acc_nav) / prev.unit_nav, BASIS_ACCUM) \
                if (cur.acc_nav is not None and prev.acc_nav is not None) \
                else (cur.unit_nav / prev.unit_nav - 1.0, BASIS_PRICE)
        elif mode == "daily_growth":
            got = _leg(cur, prev, 0.0, 1.0)
        else:
            got = _leg(cur, prev, div, split)
        if got is None:
            out.dropped += 1
            continue
        ret, basis = got
        out.days.append(cur.nav_date)
        out.returns.append(ret)
        out.basis.append(basis)
    out.events_applied = len(used_event_days)
    out.events_orphan = max(0, out.events_seen - out.events_applied)
    return out


def summarize(series: ReturnSeries, *, period_days: int = 365,
              risk_free_rate: float = 0.0, mar: float = 0.0) -> dict[str, Any]:
    """用生产同一套风险公式汇总（shadow 阶段只读，不写库）。"""
    if series.n == 0 or series.span_days <= 0:
        return {"ok": False, "reason": "empty_window" if series.n == 0 else "non_positive_span",
                "n": series.n, "basis": series.basis_counts()}
    m = risk.compute(series.returns, series.span_days, risk_free_rate=risk_free_rate,
                     mar=mar, period_days=period_days)
    m["ok"] = True
    m["basis"] = series.basis_counts()
    m["events_seen"] = series.events_seen
    m["events_applied"] = series.events_applied
    m["events_orphan"] = series.events_orphan
    m["dropped"] = series.dropped
    m["span_days"] = series.span_days
    m["first_return_day"] = series.days[0] if series.days else None
    m["last_day"] = series.days[-1] if series.days else None
    return m


def shadow_metrics(conn: sqlite3.Connection, fcode: str, *, as_of: str,
                   period_days: int = 365, risk_free_rate: float = 0.0,
                   mar: float = 0.0, modes: tuple[str, ...] = MODES
                   ) -> dict[str, Any]:
    """同一 (基金, 截止日, 周期) 在四种口径下的指标对照，供实验 B 使用。"""
    out: dict[str, Any] = {"fcode": fcode, "as_of": as_of, "period_days": period_days}
    for mode in modes:
        s = build_returns(conn, fcode, as_of=as_of, period_days=period_days, mode=mode)
        out[mode] = summarize(s, period_days=period_days,
                              risk_free_rate=risk_free_rate, mar=mar)
    return out
