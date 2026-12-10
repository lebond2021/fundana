"""F-57：指标日快照缺列/缺周期时，PIT 读取层的补齐语义。

背景（生产 run 20261209T073753-screen-a6bbca，连续 3 轮）：
  * 日快照没有 positive_ratio_pct → 增强债榜 875 只候选 100% positive:missing；
  * 日快照只写 90/365/1095 → 长期核心榜 has_5y_annual 恒 False。
修复分两层：写入层（0057 列 + DAILY_PERIODS 扩容）与读取层（这里测的补数）。
读取层补出来的值不得冒充"当时落盘的快照"：只补已有基金的缺列/缺周期，
被补的位置在 meta 里单列计数。
"""
from __future__ import annotations

import sqlite3
import unittest

from fundana.metrics import engine as engine_mod
from fundana.metrics import pit

SCHEMA = """
CREATE TABLE fund_metric(
  fcode TEXT, period_days INTEGER, formula_contract TEXT, start_date TEXT, end_date TEXT,
  n_obs INTEGER, years REAL, total_return_pct REAL, annual_dec REAL, vol_dec REAL,
  sharpe REAL, sortino REAL, calmar_dec REAL, mdd_dec REAL, positive_ratio_pct REAL,
  non_negative_ratio_pct REAL, flat_ratio_pct REAL, fee_pct REAL, undefined_reasons_json TEXT,
  computed_at TEXT, nav_sig TEXT, dd_duration_obs INTEGER, sharpe_t REAL, var95_dec REAL,
  cvar5_dec REAL, raw_sharpe REAL, raw_sortino REAL, raw_calmar REAL,
  sharpe_cap_hit INTEGER, sortino_cap_hit INTEGER, calmar_cap_hit INTEGER,
  median_gap_days REAL, min_points_used INTEGER, p75_gap_days REAL,
  PRIMARY KEY(fcode, period_days, formula_contract));
CREATE TABLE fund_metric_daily(
  fcode TEXT, as_of TEXT, period_days INTEGER, formula_contract TEXT, n_obs INTEGER,
  years REAL, total_return_pct REAL, annual_dec REAL, vol_dec REAL, sharpe REAL,
  sortino REAL, calmar_dec REAL, mdd_dec REAL, non_negative_ratio_pct REAL, fee_pct REAL,
  undefined INTEGER NOT NULL DEFAULT 0, computed_at TEXT,
  positive_ratio_pct REAL, flat_ratio_pct REAL,
  PRIMARY KEY(fcode, as_of, period_days, formula_contract));
"""

CONTRACT = "test-contract-1"


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _latest(conn, code, period, *, end="2026-12-08", annual=0.03, positive=61.5, flat=2.0):
    conn.execute(
        "INSERT INTO fund_metric(fcode, period_days, formula_contract, end_date, annual_dec,"
        " vol_dec, sharpe, sortino, calmar_dec, mdd_dec, positive_ratio_pct,"
        " non_negative_ratio_pct, flat_ratio_pct, n_obs, years)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (code, period, CONTRACT, end, annual, 0.02, 1.1, 1.3, 2.0, 0.01, positive,
         95.0, flat, 250, 1.0))


def _daily(conn, code, period, *, positive=None, flat=None, as_of="2026-12-08"):
    conn.execute(
        "INSERT INTO fund_metric_daily(fcode, as_of, period_days, formula_contract, n_obs,"
        " years, annual_dec, mdd_dec, positive_ratio_pct, flat_ratio_pct, undefined, computed_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,0,?)",
        (code, as_of, period, CONTRACT, 250, 1.0, 0.03, 0.01, positive, flat, "2026-12-08T17:00:00"))


class FillColumnsTest(unittest.TestCase):
    def test_missing_positive_and_flat_are_filled_from_latest(self):
        conn = _conn()
        _daily(conn, "000001", 365)
        _latest(conn, "000001", 365, positive=61.5, flat=2.0)
        metrics, meta = pit.load_as_of(conn, "2026-12-08", CONTRACT)
        row = metrics["000001"][365]
        self.assertEqual(row["positive_ratio_pct"], 61.5)
        self.assertEqual(row["flat_ratio_pct"], 2.0)
        self.assertEqual(meta["source"], pit.SOURCE_DAILY)
        self.assertEqual(meta["filled_fields"], 2)
        self.assertEqual(meta["filled_rows"], 1)
        self.assertEqual(meta["reason"], "as_of_snapshot_filled")

    def test_already_present_values_win(self):
        conn = _conn()
        _daily(conn, "000001", 365, positive=55.0, flat=1.0)
        _latest(conn, "000001", 365, positive=99.0, flat=9.0)
        metrics, meta = pit.load_as_of(conn, "2026-12-08", CONTRACT)
        self.assertEqual(metrics["000001"][365]["positive_ratio_pct"], 55.0)
        self.assertEqual(meta["filled_fields"], 0)
        self.assertEqual(meta["reason"], "as_of_snapshot")


class FillPeriodsTest(unittest.TestCase):
    def test_missing_period_is_filled(self):
        conn = _conn()
        for period in (90, 365, 1095):
            _daily(conn, "000001", period, positive=60.0, flat=1.0)
        _latest(conn, "000001", 1825, annual=0.05)
        metrics, meta = pit.load_as_of(conn, "2026-12-08", CONTRACT)
        self.assertIn(1825, metrics["000001"])
        self.assertAlmostEqual(metrics["000001"][1825]["annual_dec"], 0.05)
        self.assertEqual(meta["filled_rows"], 1)

    def test_lookahead_period_is_not_filled(self):
        conn = _conn()
        _daily(conn, "000001", 365, positive=60.0, flat=1.0)
        _latest(conn, "000001", 1825, end="2026-12-09")   # 窗口末日越过 as_of
        metrics, _meta = pit.load_as_of(conn, "2026-12-08", CONTRACT)
        self.assertNotIn(1825, metrics["000001"])

    def test_fund_absent_from_snapshot_is_not_imported(self):
        """整只基金不在当日快照里时不得搬进来 —— 那是用最新一期冒充快照。"""
        conn = _conn()
        _daily(conn, "000001", 365, positive=60.0, flat=1.0)
        _latest(conn, "000002", 365)
        metrics, meta = pit.load_as_of(conn, "2026-12-08", CONTRACT)
        self.assertNotIn("000002", metrics)
        self.assertEqual(meta["filled_codes"], 0)


class DailyWriterTest(unittest.TestCase):
    def test_writer_persists_positive_and_flat(self):
        conn = _conn()
        engine_mod._write_daily(conn, "000001", "2026-12-08", 365, CONTRACT,
                                {"n_obs": 250, "years": 1.0, "annual_dec": 0.03,
                                 "positive_ratio_pct": 61.5, "flat_ratio_pct": 2.0},
                                0.3, undefined=False)
        row = conn.execute("SELECT positive_ratio_pct, flat_ratio_pct FROM fund_metric_daily"
                           " WHERE fcode='000001' AND period_days=365").fetchone()
        self.assertEqual(row["positive_ratio_pct"], 61.5)
        self.assertEqual(row["flat_ratio_pct"], 2.0)

    def test_writer_tolerates_old_schema_without_columns(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            "CREATE TABLE fund_metric_daily(fcode TEXT, as_of TEXT, period_days INTEGER,"
            " formula_contract TEXT, n_obs INTEGER, years REAL, total_return_pct REAL,"
            " annual_dec REAL, vol_dec REAL, sharpe REAL, sortino REAL, calmar_dec REAL,"
            " mdd_dec REAL, non_negative_ratio_pct REAL, fee_pct REAL, undefined INTEGER,"
            " computed_at TEXT, PRIMARY KEY(fcode, as_of, period_days, formula_contract));")
        engine_mod._write_daily(conn, "000001", "2026-12-08", 90, CONTRACT,
                                {"annual_dec": 0.01, "positive_ratio_pct": 50.0}, None,
                                undefined=False)
        row = conn.execute("SELECT annual_dec FROM fund_metric_daily").fetchone()
        self.assertAlmostEqual(row["annual_dec"], 0.01)


class DailyPeriodsTest(unittest.TestCase):
    def test_all_screened_periods_are_persisted(self):
        for period in (30, 90, 180, 365, 730, 1095, 1825):
            self.assertIn(period, engine_mod.DAILY_PERIODS)


if __name__ == "__main__":
    unittest.main()
