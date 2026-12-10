"""P1-5：持仓披露时点（期末 != 可用日）。"""
from __future__ import annotations

import sqlite3
import unittest
from datetime import date

from fundana import disclosure, risk_gate

SCHEMA = """
CREATE TABLE fund_holding_bond(fcode TEXT, report_period TEXT, bond_code TEXT,
                               bond_name TEXT, pct_nav REAL, bond_class TEXT);
CREATE TABLE fund(fcode TEXT PRIMARY KEY, name TEXT, estab_date TEXT);
CREATE TABLE fund_style(fcode TEXT PRIMARY KEY, style_code TEXT);
CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL, acc_nav REAL);
CREATE TABLE src_pzd_profile(code TEXT, business_date TEXT, asset_alloc_json TEXT);
"""


class PeriodEndTest(unittest.TestCase):
    def test_quarter_and_iso_forms(self):
        self.assertEqual(disclosure.period_end("2026Q3"), date(2026, 9, 30))
        self.assertEqual(disclosure.period_end("2026Q1"), date(2026, 3, 31))
        self.assertEqual(disclosure.period_end("2026-06-30"), date(2026, 6, 30))
        self.assertIsNone(disclosure.period_end("bad"))
        self.assertIsNone(disclosure.period_end(""))


class LagTest(unittest.TestCase):
    def test_lag_by_report_type(self):
        self.assertEqual(disclosure.disclosure_lag_days("2026Q3"), disclosure.QUARTER_LAG_DAYS)
        self.assertEqual(disclosure.disclosure_lag_days("2026-03-31"), disclosure.QUARTER_LAG_DAYS)
        self.assertEqual(disclosure.disclosure_lag_days("2026-06-30"),
                         disclosure.SEMI_ANNUAL_LAG_DAYS)
        self.assertEqual(disclosure.disclosure_lag_days("2025-12-31"),
                         disclosure.ANNUAL_LAG_DAYS)
        self.assertEqual(disclosure.disclosure_lag_days("bad"), disclosure.FALLBACK_LAG_DAYS)

    def test_disclosed_on_boundary(self):
        # 2026Q3 期末 9-30 + 21 天 = 10-21
        self.assertFalse(disclosure.disclosed_on("2026Q3", "2026-10-20"))
        self.assertTrue(disclosure.disclosed_on("2026Q3", "2026-10-21"))
        # 年报 12-31 + 90 天 = 次年 3-31
        self.assertFalse(disclosure.disclosed_on("2025-12-31", "2026-03-30"))
        self.assertTrue(disclosure.disclosed_on("2025-12-31", "2026-03-31"))
        self.assertFalse(disclosure.disclosed_on("bad", "2026-10-21"))

    def test_usable_periods_filters_and_sorts(self):
        periods = ["2026Q3", "2026Q2", "2026Q1", "2025-12-31"]
        # 2025 年报（12-31 期末 + 90 天 = 2026-03-31）在 10-25 早已披露
        self.assertEqual(disclosure.usable_periods(periods, "2026-10-25"),
                         ["2025-12-31", "2026Q1", "2026Q2", "2026Q3"])
        # 4-05 时 2026Q1（期末 3-31 + 21 天 = 4-21）尚未披露，只剩年报
        self.assertEqual(disclosure.usable_periods(periods, "2026-04-05"), ["2025-12-31"])
        self.assertEqual(disclosure.usable_periods(periods, "2026-04-21"),
                         ["2025-12-31", "2026Q1"])
        self.assertEqual(disclosure.usable_periods([], "2026-10-25"), [])


class RiskGateDisclosureTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def tearDown(self):
        self.conn.close()

    def add(self, period, pct=10.0, fcode="X"):
        self.conn.execute("INSERT INTO fund_holding_bond VALUES(?,?,?,?,?,?)",
                          (fcode, period, "B" + period, "某信用债", pct, "credit"))

    def test_latest_disclosed_period_respects_lag(self):
        self.add("2026Q3")
        self.add("2026Q2")
        self.assertEqual(risk_gate.latest_disclosed_period(self.conn, "X", "2026-10-05"), "2026Q2")
        self.assertEqual(risk_gate.latest_disclosed_period(self.conn, "X", "2026-10-21"), "2026Q3")
        self.assertIsNone(risk_gate.latest_disclosed_period(self.conn, "NOPE", "2026-10-21"))

    def test_holdings_risk_does_not_use_undisclosed_quarter(self):
        self.add("2026Q3", 90.0)
        early = risk_gate.holdings_risk(self.conn, "X", "2026-10-05")
        self.assertFalse(early["available"])
        self.assertIsNone(early["report_period"])
        self.assertEqual(early["reason"], "no_holdings")
        late = risk_gate.holdings_risk(self.conn, "X", "2026-10-21")
        self.assertTrue(late["available"])
        self.assertEqual(late["report_period"], "2026Q3")

    def test_falls_back_to_previous_quarter_before_disclosure(self):
        self.add("2026Q3", 90.0)
        self.add("2026Q2", 30.0)
        h = risk_gate.holdings_risk(self.conn, "X", "2026-10-05")
        self.assertTrue(h["available"])
        self.assertEqual(h["report_period"], "2026Q2")
        self.assertAlmostEqual(h["top1_pct"], 30.0)

    def test_annual_report_waits_ninety_days(self):
        self.add("2025-12-31")
        self.assertIsNone(risk_gate.latest_disclosed_period(self.conn, "X", "2026-03-15"))
        self.assertEqual(risk_gate.latest_disclosed_period(self.conn, "X", "2026-04-01"),
                         "2025-12-31")


if __name__ == "__main__":
    unittest.main()
