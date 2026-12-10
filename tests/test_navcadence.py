"""navcadence 单元测试（Stage 6.1 §四）。"""
from __future__ import annotations

import unittest
from datetime import date, timedelta

from fundana import navcadence as nc


def _dates(start: str, n: int, step_days: int) -> list[str]:
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=step_days * i)).isoformat() for i in range(n)]


def _weekdays(start: str, n: int) -> list[str]:
    out, cur = [], date.fromisoformat(start)
    while len(out) < n:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


class WeekdayMathTest(unittest.TestCase):
    def test_friday_to_monday_is_one(self):
        self.assertEqual(nc.weekdays_between(date(2026, 12, 4), date(2026, 12, 7)), 1)

    def test_same_day_is_zero(self):
        self.assertEqual(nc.weekdays_between(date(2026, 12, 4), date(2026, 12, 4)), 0)

    def test_week_span(self):
        self.assertEqual(nc.weekdays_between(date(2026, 12, 4), date(2026, 12, 11)), 5)

    def test_next_weekday_skips_weekend(self):
        self.assertEqual(nc.next_weekday(date(2026, 12, 4)), date(2026, 12, 7))


class ClassifyTest(unittest.TestCase):
    def test_daily_fund(self):
        ds = _weekdays("2026-06-01", 120)
        c = nc.classify(ds, "2026-12-08")
        self.assertEqual(c["schedule_class"], nc.DAILY)
        self.assertEqual(c["reason"], "consecutive_trading_days")
        self.assertEqual(c["median_gap_td"], 1)

    def test_weekly_fund(self):
        ds = _dates("2026-06-05", 26, 7)
        c = nc.classify(ds, "2026-12-08")
        self.assertEqual(c["schedule_class"], nc.WEEKLY)
        self.assertEqual(c["median_gap_natural"], 7)
        self.assertEqual(c["cadence_weekday"], 4)

    def test_regime_shift_daily_to_weekly(self):
        """长期日更、最近三周改周更：必须按近期判 weekly（生产 003450 的形态）。"""
        daily = _weekdays("2026-06-01", 120) + ["2026-11-24"]
        tail = ["2026-12-01", "2026-12-08"]
        c = nc.classify(daily + tail, "2026-12-08")
        self.assertEqual(c["schedule_class"], nc.WEEKLY)
        self.assertEqual(c["reason"], "regime_shift_to_weekly")

    def test_insufficient_history_is_unknown(self):
        c = nc.classify(["2026-12-01", "2026-12-08"], "2026-12-08")
        self.assertEqual(c["schedule_class"], nc.UNKNOWN_SCHEDULE)
        self.assertEqual(c["reason"], "insufficient_history")

    def test_liquidated_is_lifecycle_pending(self):
        c = nc.classify(_weekdays("2026-06-01", 60), "2026-12-08", active=False)
        self.assertEqual(c["schedule_class"], nc.LIFECYCLE_PENDING)
        self.assertEqual(c["reason"], "not_active")

    def test_new_fund_within_grace(self):
        c = nc.classify([], "2026-12-08", estab="2026-11-20")
        self.assertEqual(c["schedule_class"], nc.LIFECYCLE_PENDING)
        self.assertEqual(c["reason"], "within_grace")

    def test_future_dates_are_ignored(self):
        """PIT：as_of 之后的净值不得参与分类。"""
        ds = _weekdays("2026-06-01", 60) + ["2026-12-09", "2026-12-10"]
        c = nc.classify(ds, "2026-12-08")
        self.assertEqual(c["obs"], 60)
        self.assertNotIn(c["last_nav_date"], ("2026-12-09", "2026-12-10"))


class ExpectedCalendarTest(unittest.TestCase):
    def test_daily_expected_every_weekday(self):
        self.assertTrue(nc.expected_on(nc.DAILY, "2026-12-08", 1))
        self.assertFalse(nc.expected_on(nc.DAILY, "2026-12-05", 5))

    def test_weekly_only_on_cadence_weekday(self):
        self.assertTrue(nc.expected_on(nc.WEEKLY, "2026-12-04", 4))
        self.assertFalse(nc.expected_on(nc.WEEKLY, "2026-12-08", 4))

    def test_irregular_never_expected(self):
        self.assertFalse(nc.expected_on(nc.IRREGULAR, "2026-12-04", 4))


class GapStateTest(unittest.TestCase):
    def _hist(self):
        return ["2026-11-13", "2026-11-20", "2026-11-27", "2026-12-04", "2026-12-08"]

    def test_weekly_skipped_day_is_not_expected(self):
        st = nc.gap_state(nc.WEEKLY, "2026-12-03", "2026-12-08", None, "2026-12-08",
                          cadence_wd=4, dates=self._hist())
        self.assertEqual(st, "not_expected")

    def test_weekly_gap_on_disclosure_day_is_due(self):
        st = nc.gap_state(nc.WEEKLY, "2026-11-27", "2026-12-08", None, "2026-12-08",
                          cadence_wd=4, dates=["2026-11-20", "2026-12-04"])
        self.assertEqual(st, "not_expected")  # 11-20→12-04 跨 10 个交易日，中间本就没有
        st2 = nc.gap_state(nc.WEEKLY, "2026-12-04", "2026-12-08", None, "2026-12-08",
                           cadence_wd=4, dates=["2026-11-27", "2026-12-08"])
        self.assertEqual(st2, "not_expected")

    def test_weekly_day_between_two_close_disclosures_is_due(self):
        st = nc.gap_state(nc.WEEKLY, "2026-12-01", "2026-12-08", None, "2026-12-08",
                          cadence_wd=4, dates=["2026-11-27", "2026-12-02"])
        self.assertEqual(st, "due")

    def test_future_gap_is_not_due(self):
        st = nc.gap_state(nc.DAILY, "2026-12-09", "2026-12-08", None, "2026-12-08")
        self.assertEqual(st, "not_due")

    def test_daily_weekend_gap_is_not_expected(self):
        st = nc.gap_state(nc.DAILY, "2026-12-05", "2026-12-04", None, "2026-12-08")
        self.assertEqual(st, "not_expected")

    def test_irregular_gap_stays_due(self):
        st = nc.gap_state(nc.IRREGULAR, "2026-12-03", "2026-12-08", None, "2026-12-08")
        self.assertEqual(st, "due")

    def test_liquidated_gap_is_not_expected(self):
        st = nc.gap_state(nc.LIFECYCLE_PENDING, "2026-12-03", None, None, "2026-12-08",
                          reason="not_active")
        self.assertEqual(st, "not_expected")

    def test_grace_gap_is_not_due(self):
        st = nc.gap_state(nc.LIFECYCLE_PENDING, "2026-12-03", None, None, "2026-12-08",
                          reason="within_grace")
        self.assertEqual(st, "not_due")


if __name__ == "__main__":
    unittest.main()
