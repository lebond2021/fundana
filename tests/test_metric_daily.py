"""P1-7：指标日快照 + sortino 口径 + max_gap 配置生效。"""
from __future__ import annotations

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from fundana import db
from fundana.metrics import contract, risk, window as window_mod
from fundana.metrics.engine import DAILY_PERIODS, compute_fund


class StubCfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"

    def get(self, *keys, default=None):
        return default


def seed_nav(conn, fcode="000003", days=800, daily=0.0002, start="2023-01-02", skip_dates=()):
    d0 = date.fromisoformat(start)
    wealth = 1.0
    rows = []
    i = 0
    skip = set(skip_dates)
    while len(rows) < days:
        d = d0 + timedelta(days=i)
        i += 1
        if d.weekday() >= 5 or d.isoformat() in skip:
            continue
        wealth *= (1 + daily)
        rows.append((fcode, d.isoformat(), round(wealth, 6), round(wealth, 6), daily * 100,
                     "em_pzd", "0" * 64, 0))
    conn.executemany("INSERT INTO fund_nav_daily(fcode,nav_date,unit_nav,acc_nav,growth_pct,"
                     "nav_source,raw_sha256,revision_no) VALUES(?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    return rows


class MetricDailyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_0042_creates_table_with_pk(self):
        applied = [r[0] for r in self.conn.execute("SELECT version FROM schema_migration")]
        self.assertIn("0042_metric_daily.sql", applied)
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(fund_metric_daily)")}
        for name in ("fcode", "as_of", "period_days", "formula_contract", "annual_dec",
                     "sharpe", "sortino", "calmar_dec", "mdd_dec", "non_negative_ratio_pct",
                     "fee_pct", "undefined", "computed_at"):
            self.assertIn(name, cols)
        self.assertEqual(db.migrate(self.conn), [])

    def test_compute_writes_three_periods_and_is_idempotent(self):
        rows_nav = seed_nav(self.conn, days=800)
        as_of = rows_nav[-1][1]          # 用序列末日期，避免尾部空洞被判 fatal
        res = compute_fund(self.conn, self.cfg, "000003", as_of)
        self.assertTrue(res["ok"])
        rows = self.conn.execute(
            "SELECT period_days, annual_dec, sharpe, undefined FROM fund_metric_daily"
            " WHERE fcode=? AND as_of=? ORDER BY period_days", ("000003", as_of)).fetchall()
        self.assertEqual([r["period_days"] for r in rows], list(DAILY_PERIODS))
        # 800 天序列：30–1095 窗口都可算，1825 窗口点数不足必须如实标 undefined，
        # 不能用零补齐或旧值兜底（F-46/F-57）。
        by_period = {r["period_days"]: r["undefined"] for r in rows}
        for period in DAILY_PERIODS:
            if period <= 1095:
                self.assertEqual(by_period[period], 0, "period %s 不应 undefined" % period)
        self.assertEqual(by_period[1825], 1)
        self.assertIsNotNone(rows[1]["annual_dec"])
        # 重复计算不新增行（PK 去重），值保持
        compute_fund(self.conn, self.cfg, "000003", as_of)
        n = self.conn.execute("SELECT COUNT(*) c FROM fund_metric_daily").fetchone()["c"]
        self.assertEqual(n, len(DAILY_PERIODS))

    def test_short_history_marks_undefined(self):
        rows_nav = seed_nav(self.conn, days=120)
        compute_fund(self.conn, self.cfg, "000003", rows_nav[-1][1])
        row = self.conn.execute(
            "SELECT undefined, annual_dec FROM fund_metric_daily WHERE fcode=?"
            " AND period_days=365", ("000003",)).fetchone()
        self.assertEqual(row["undefined"], 1)
        self.assertIsNone(row["annual_dec"])

    def test_dry_run_does_not_write(self):
        rows_nav = seed_nav(self.conn, days=400)
        compute_fund(self.conn, self.cfg, "000003", rows_nav[-1][1], dry_run=True)
        n = self.conn.execute("SELECT COUNT(*) c FROM fund_metric_daily").fetchone()["c"]
        self.assertEqual(n, 0)


class SortinoTest(unittest.TestCase):
    """F-47 §7.1：分子与分母必须同用 MAR（旧实现分子扣 rf、分母按 MAR，两个门槛混用）。"""

    def _dd(self, rets, out, mar):
        import math
        freq = max(1.0, min(252.0, len(rets) / out["years"]))
        mar_per = (1.0 + mar) ** (1.0 / freq) - 1.0
        downs = [min(r - mar_per, 0.0) for r in rets]
        return math.sqrt(sum(d * d for d in downs) / len(rets)) * math.sqrt(freq), freq

    def test_mar_zero_keeps_positive_returns_out_of_downside(self):
        rets = [0.001] * 200 + [-0.002] * 50
        out = risk.compute(rets, 365, risk_free_rate=0.0164, mar=0.0, period_days=365,
                           trading_days=252, caps=contract.CAPS)
        dd, _freq = self._dd(rets, out, 0.0)
        self.assertAlmostEqual(out["raw_sortino"], out["annual_dec"] / dd, places=6)
        self.assertEqual(out["mar_per"], 0.0)
        # 旧口径（分子扣 rf、分母按 0）必须不同：口径已变，不能静默回退
        self.assertNotAlmostEqual(out["raw_sortino"],
                                  (out["annual_dec"] - 0.0164) / dd, places=6)

    def test_mar_nonzero_is_compounded_per_period(self):
        rets = [0.001] * 200 + [-0.002] * 50
        mar = 0.02
        out = risk.compute(rets, 365, risk_free_rate=0.0164, mar=mar, period_days=365,
                           trading_days=252, caps=contract.CAPS)
        dd, freq = self._dd(rets, out, mar)
        self.assertAlmostEqual(out["mar_per"], (1.0 + mar) ** (1.0 / freq) - 1.0, places=15)
        self.assertAlmostEqual(out["raw_sortino"], (out["annual_dec"] - mar) / dd, places=6)
        # 单利折算 mar/freq 与复利口径不同源，必须能区分
        self.assertGreater(abs(out["mar_per"] - mar / freq), 0.0)


class MaxGapConfigTest(unittest.TestCase):
    def _series(self, skip):
        rows = []
        d0 = date.fromisoformat("2024-01-01")
        for i in range(400):
            d = d0 + timedelta(days=i)
            if d.weekday() >= 5 or d.isoformat() in skip:
                continue
            rows.append(window_mod.NavRow(d.isoformat(), 1.0 + i * 1e-5, None, 0.0))
        return rows

    def test_config_cap_tightens_gap_check(self):
        # 中间挖 20 天连续空洞（含周末）
        skip = {(date.fromisoformat("2024-03-01") + timedelta(days=k)).isoformat() for k in range(20)}
        series = self._series(skip)
        as_of = series[-1].nav_date
        auto = window_mod.build_window(series, 365, as_of)
        self.assertNotIn("gap_exceeded", " ".join(auto.reasons))
        capped = window_mod.build_window(series, 365, as_of, max_gap_days=14)
        self.assertIn("gap_exceeded", " ".join(capped.reasons))

    def test_max_gap_only_tightens(self):
        self.assertEqual(window_mod.max_gap(7, 14), 7)
        self.assertEqual(window_mod.max_gap(365, 14), 14)
        self.assertEqual(window_mod.max_gap(365, None), 45)
        self.assertEqual(window_mod.max_gap(365, 0), 45)


if __name__ == "__main__":
    unittest.main()
