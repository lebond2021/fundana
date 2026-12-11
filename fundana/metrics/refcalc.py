"""P0-3 独立参考实现（refcalc）：与生产 metrics 链路完全分离的第二套算法。

用途：用真实净值 + 真实公司行为事件，独立重算区间收益/年化/波动/回撤/Sharpe/
Sortino/Calmar，再与 fund_metric_daily 逐值比较，暴露生产口径的错误。

刻意不复用 fundana.metrics.* 的任何函数（包括 window/risk）：
* 不借用生产的分红判定启发式；分红/拆分一律来自真实事件证据（fund_corporate_action）；
* 不借用生产的 winsor/CAPS；异常值照实输出，比较时由调用方决定容差；
* 只用公开公式：链式收益、对数无关的算术年化、样本标准差、下行偏差。

生产链路不得 import 本模块（tests/test_refcalc.py 有守护）。
"""
from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Iterable

TRADING_DAYS = 252
ANNUAL_BASIS = 365.25
__all__ = ["SeriesPoint", "RefSeries", "build_series", "compute", "compare_with_metric"]


@dataclass
class SeriesPoint:
    day: str
    unit_nav: float
    acc_nav: float | None
    dividend: float = 0.0      # 每份现金分红（元，除息日）
    split_factor: float = 1.0  # 拆分/折算因子（1 份 → factor 份）


@dataclass
class RefSeries:
    fcode: str
    points: list[SeriesPoint] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)   # 缺价/非法值的日期
    event_days: int = 0

    @property
    def first(self) -> str | None:
        return self.points[0].day if self.points else None

    @property
    def last(self) -> str | None:
        return self.points[-1].day if self.points else None


def _f(value: Any) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def build_series(conn: sqlite3.Connection, fcode: str, start: str, end: str) -> RefSeries:
    """取真实净值 + 真实事件，构造独立序列（缺价直接丢弃并记账，不补造）。"""
    out = RefSeries(fcode=fcode)
    rows = conn.execute(
        "SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily"
        " WHERE fcode=? AND nav_date>=? AND nav_date<=? ORDER BY nav_date",
        (fcode, start, end)).fetchall()
    divs: dict[str, float] = {}
    splits: dict[str, float] = {}
    has_ca = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                          " AND name='fund_corporate_action'").fetchone() is not None
    if has_ca:
        for r in conn.execute(
                "SELECT event_type, ex_date, cash_per_unit, split_factor"
                " FROM fund_corporate_action WHERE fcode=? AND ex_date>=? AND ex_date<=?",
                (fcode, start, end)):
            if r[0] == "dividend" and r[2]:
                divs[r[1]] = divs.get(r[1], 0.0) + float(r[2])
            elif r[0] in ("split", "convert") and r[3]:
                splits[r[1]] = float(r[3])
    for r in rows:
        nav = _f(r["unit_nav"])
        if nav is None:
            out.dropped.append(str(r["nav_date"]))
            continue
        out.points.append(SeriesPoint(day=str(r["nav_date"]), unit_nav=nav,
                                      acc_nav=_f(r["acc_nav"]),
                                      dividend=divs.get(str(r["nav_date"]), 0.0),
                                      split_factor=splits.get(str(r["nav_date"]), 1.0)))
    out.event_days = len(set(list(divs) + list(splits)))
    return out


def _returns(series: RefSeries) -> list[float]:
    r: list[float] = []
    pts = series.points
    for i in range(1, len(pts)):
        prev, cur = pts[i - 1], pts[i]
        # 经济收益：拆分后份额 s、每份现金 D → (s*nav_t + D)/nav_{t-1} − 1
        numer = cur.unit_nav * cur.split_factor + cur.dividend
        r.append(numer / prev.unit_nav - 1.0)
    return r


def compute(series: RefSeries, *, rf: float = 0.0, mar: float = 0.0) -> dict[str, Any]:
    """独立计算：链式总收益 / 算术年化 / 样本波动 / 最大回撤 / Sharpe / Sortino / Calmar。"""
    pts = series.points
    if len(pts) < 3:
        return {"ok": False, "reason": "insufficient_points", "n_obs": len(pts)}
    rets = _returns(series)
    if not rets:
        return {"ok": False, "reason": "no_returns", "n_obs": len(pts)}
    try:
        from datetime import date
        d0 = date.fromisoformat(pts[0].day)
        d1 = date.fromisoformat(pts[-1].day)
    except ValueError:
        return {"ok": False, "reason": "bad_date", "n_obs": len(pts)}
    span_days = (d1 - d0).days
    if span_days <= 0:
        return {"ok": False, "reason": "zero_span", "n_obs": len(pts)}
    eq = 1.0
    peak = 1.0
    mdd = 0.0
    for x in rets:
        eq *= (1.0 + x)
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1.0)
    total = eq - 1.0
    annual = (1.0 + total) ** (ANNUAL_BASIS / span_days) - 1.0 if total > -1 else -1.0

    n = len(rets)
    mean = sum(rets) / n
    var = sum((x - mean) ** 2 for x in rets) / (n - 1) if n > 1 else 0.0
    vol = math.sqrt(var) * math.sqrt(TRADING_DAYS)

    mar_per = (1.0 + mar) ** (1.0 / TRADING_DAYS) - 1.0
    downs = [min(0.0, x - mar_per) ** 2 for x in rets]
    dd = math.sqrt(sum(downs) / n) * math.sqrt(TRADING_DAYS)

    sharpe = (annual - rf) / vol if vol > 0 else None
    sortino = (annual - mar) / dd if dd > 0 else None
    calmar = (annual / abs(mdd)) if mdd < 0 else None
    return {"ok": True, "n_obs": len(pts), "n_returns": n, "span_days": span_days,
            "total_return_pct": total * 100.0, "annual_dec": annual, "vol_dec": vol,
            "mdd_dec": mdd, "sharpe": sharpe, "sortino": sortino, "calmar": calmar,
            "event_days": series.event_days, "dropped": len(series.dropped)}


TOLERANCE = 1e-9
CAPS = {"sharpe": 5.0, "sortino": 10.0, "calmar": 20.0}  # 与 metrics/contract.py 同步


def compare_with_metric(conn: sqlite3.Connection, fcode: str, *, as_of: str,
                        period_days: int = 365, rf: float = 0.0, mar: float = 0.0
                        ) -> dict[str, Any]:
    """把独立计算结果与库内 fund_metric_daily 同一 (as_of, period) 逐字段比较。"""
    from datetime import date, timedelta
    end = as_of
    start = (date.fromisoformat(as_of) - timedelta(days=period_days)).isoformat()
    series = build_series(conn, fcode, start, end)
    mine = compute(series, rf=rf, mar=mar)
    row = conn.execute(
        "SELECT formula_contract, n_obs, total_return_pct, annual_dec, vol_dec, mdd_dec,"
        " sharpe, sortino, calmar_dec, undefined FROM fund_metric_daily"
        " WHERE fcode=? AND as_of=? AND period_days=? ORDER BY formula_contract DESC LIMIT 1",
        (fcode, as_of, period_days)).fetchone()
    if row is None:
        return {"fcode": fcode, "ref": mine, "prod": None, "status": "no_metric_row"}
    prod = {"formula_contract": row[0], "n_obs": row[1], "total_return_pct": row[2],
            "annual_dec": row[3], "vol_dec": row[4], "mdd_dec": row[5], "sharpe": row[6],
            "sortino": row[7], "calmar": row[8], "undefined": row[9]}
    diffs: dict[str, Any] = {}
    capped: dict[str, int] = {}
    for key in ("total_return_pct", "annual_dec", "vol_dec", "mdd_dec", "sharpe",
                "sortino", "calmar"):
        a, b = mine.get(key), prod.get(key)
        if a is None or b is None:
            diffs[key] = None
            continue
        cap = CAPS.get(key)
        # 生产把 sharpe/sortino/calmar 截断在 contract.CAPS（sharpe 5.0 / sortino 10.0 / calmar 20）。
        # 参考实现同一口径截断后再比，否则"生产触顶 5.0、参考 8.3"会被误记成 3.3 的误差。
        if cap is not None:
            if abs(float(b) - float(cap)) < 1e-9 or float(a) > float(cap):
                capped[key] = capped.get(key, 0) + 1
            a = min(float(a), float(cap))
        diffs[key] = round(float(a) - float(b), 12)
    return {"fcode": fcode, "ref": mine, "prod": prod, "diff": diffs,
            "capped": capped, "status": "ok" if mine.get("ok") else "ref_unavailable"}
