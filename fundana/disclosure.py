"""持仓披露时点（P1-5）：report_period 是报告期末，不是可用日。

原实现直接取「报告期末 <= as_of」的最新一期持仓，等于假设报告在期末当天就已公开。
实际按《公开募集证券投资基金信息披露管理办法》：季报在季度结束后 15 个工作日内、
半年报 60 日内、年报 90 日内披露。用未披露的持仓打分就是前视偏差（lookahead），
回测会被系统性抬高。这里把「期末 + 法定披露上限」作为可用日。

口径选择：取法定上限而不是典型披露日，宁可晚用也不早用（保守方向）；
未知报告期回落到 FALLBACK_LAG_DAYS。
"""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

QUARTER_LAG_DAYS = 21        # 15 个工作日 ≈ 21 天
SEMI_ANNUAL_LAG_DAYS = 60
ANNUAL_LAG_DAYS = 90
FALLBACK_LAG_DAYS = 45


def period_end(period: str) -> date | None:
    """把 2026Q3 / 2026-09-30 统一成报告期末日。"""
    s = str(period or "").strip()
    m = re.match(r"^(\d{4})Q([1-4])$", s)
    if m:
        y, q = int(m.group(1)), int(m.group(2))
        month = q * 3
        return date(y, month, calendar.monthrange(y, month)[1])
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def disclosure_lag_days(period: str) -> int:
    """该报告期的法定披露上限（天）。12 月末=年报，6 月末=半年报，其余=季报。"""
    end = period_end(period)
    if end is None:
        return FALLBACK_LAG_DAYS
    if end.month == 12:
        return ANNUAL_LAG_DAYS
    if end.month == 6:
        return SEMI_ANNUAL_LAG_DAYS
    return QUARTER_LAG_DAYS


def disclosed_on(period: str, as_of: str) -> bool:
    """该期持仓在 as_of 当天是否已经可以假定公开。"""
    end = period_end(period)
    if end is None:
        return False
    try:
        day = date.fromisoformat(str(as_of)[:10])
    except ValueError:
        return False
    return day >= end + timedelta(days=disclosure_lag_days(period))


def usable_periods(periods, as_of: str) -> list[str]:
    """过滤出 as_of 当天已披露的报告期，按期末升序。"""
    ok = [p for p in periods if disclosed_on(p, as_of)]
    return sorted(ok, key=lambda p: period_end(p) or date.min)

