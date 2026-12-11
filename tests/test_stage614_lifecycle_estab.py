"""Stage 6.14 §5.3：成立日回填（jbgk 兜底）的边界。"""
from __future__ import annotations

import sqlite3
import unittest

from fundana import lifecycle_state


DDL = [
    "CREATE TABLE fund(fcode TEXT PRIMARY KEY, estab_date TEXT)",
    "CREATE TABLE fund_metric(fcode TEXT, period_days INT, obs_freq_days INT,"
    " start_date TEXT, end_date TEXT, n_obs INT)",
    "CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT)",
    "CREATE TABLE fund_lifecycle(fcode TEXT, status TEXT, effective_date TEXT, source TEXT)",
    "CREATE TABLE fund_lifecycle_state(fcode TEXT PRIMARY KEY, lifecycle_state TEXT,"
    " disclosure_state TEXT, availability_state TEXT, estab_date TEXT, first_nav_date TEXT,"
    " last_nav_date TEXT, obs_freq_days INT, evidence TEXT, checked_at TEXT)",
    "CREATE TABLE src_jbgk_profile(code TEXT, business_date TEXT, estab_date TEXT,"
    " PRIMARY KEY(code, business_date))",
]


class EstabBackfillTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        for ddl in DDL:
            self.conn.execute(ddl)

    def tearDown(self):
        self.conn.close()

    def _fund(self, code, estab=None):
        self.conn.execute("INSERT INTO fund(fcode, estab_date) VALUES(?,?)", (code, estab))

    def _jbgk(self, code, bdate, estab):
        self.conn.execute("INSERT INTO src_jbgk_profile(code, business_date, estab_date)"
                          " VALUES(?,?,?)", (code, bdate, estab))

    def _state(self, code):
        return self.conn.execute(
            "SELECT lifecycle_state, availability_state, estab_date, evidence"
            " FROM fund_lifecycle_state WHERE fcode=?", (code,)).fetchone()

    def test_jbgk_fills_missing_establishment_date(self):
        self._fund("030029", None)
        self._jbgk("030029", "2026-12-11", "2026-12-07")
        lifecycle_state.classify(self.conn, "2026-12-11", codes=["030029"])
        life, avail, estab, ev = self._state("030029")
        self.assertEqual(estab, "2026-12-07")
        self.assertEqual(avail, "NO_VENDOR_NAV_SERIES")   # 有成立日、无净值序列
        self.assertEqual(life, "UNKNOWN")                  # 不能断言存续，也不能断言终止
        self.assertIn("src_jbgk_profile", ev)
        self.assertIn("established_without_any_nav", ev)

    def test_fund_estab_wins_over_jbgk(self):
        self._fund("000003", "2013-03-20")
        self._jbgk("000003", "2026-12-11", "2013-03-21")
        lifecycle_state.classify(self.conn, "2026-12-11", codes=["000003"])
        _, _, estab, ev = self._state("000003")
        self.assertEqual(estab, "2013-03-20")
        self.assertIn("fund.estab_date", ev)

    def test_latest_jbgk_row_is_used(self):
        self._fund("030030", None)
        self._jbgk("030030", "2026-11-30", "2026-11-20")
        self._jbgk("030030", "2026-12-11", "2026-12-07")
        lifecycle_state.classify(self.conn, "2026-12-11", codes=["030030"])
        self.assertEqual(self._state("030030")[2], "2026-12-07")

    def test_blank_jbgk_value_does_not_win(self):
        self._fund("030069", None)
        self._jbgk("030069", "2026-11-30", "2026-11-25")
        self._jbgk("030069", "2026-12-11", "")            # 最新一行是空串
        lifecycle_state.classify(self.conn, "2026-12-11", codes=["030069"])
        self.assertEqual(self._state("030069")[2], "2026-11-25")

    def test_missing_jbgk_table_is_tolerated(self):
        self.conn.execute("DROP TABLE src_jbgk_profile")
        self._fund("030070", None)
        lifecycle_state.classify(self.conn, "2026-12-11", codes=["030070"])
        life, avail, estab, _ = self._state("030070")
        self.assertIsNone(estab)
        self.assertEqual(avail, "NOT_CHECKED")
        self.assertEqual(life, "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
