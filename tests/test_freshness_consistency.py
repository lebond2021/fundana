"""同轮一致性（P0-01 / P1-01）回归：as_of 冻结、指标不得领先筛选日。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fundana import db, freshness, runcontext
from fundana.screen.engine import base_gate

from .test_screen import make_cand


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


class ConsistencyTest(unittest.TestCase):
    """复现 2026-12-08：指标算到 12-07，筛选日却被重算退回 12-04。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)
        for i in range(20):
            code = "C%03d" % i
            self.conn.execute("INSERT INTO fund(fcode, name, type_group, identity_status,"
                              " fund_status, estab_date, first_seen_date)"
                              " VALUES(?,?,?,?,?,?,?)",
                              (code, code, "bond", "ok", "active", "2015-01-01", "2020-01-01"))
            for d in ("2026-12-03", "2026-12-04"):
                self._nav(code, d)
            self.conn.execute("INSERT INTO fund_metric(fcode, period_days, formula_contract,"
                              " end_date, computed_at) VALUES(?,?,?,?,?)",
                              (code, 365, "fc1", "2026-12-04", "2026-12-08T07:30:00+08:00"))
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _nav(self, code, d, v=1.0):
        self.conn.execute(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source)"
            " VALUES(?,?,?,?,?,?)", (code, d, v, v, 0.0, "em_b1"))

    def _codes(self):
        return [r[0] for r in self.conn.execute("SELECT fcode FROM fund ORDER BY fcode")]

    def test_metric_coverage_ignores_end_date_after_as_of(self):
        # 一半基金的指标已走到 12-07：在 as_of=12-04 视角下这批必须算超前，不能算当前。
        for code in self._codes()[10:]:
            self.conn.execute("UPDATE fund_metric SET end_date='2026-12-07' WHERE fcode=?",
                              (code,))
        self.conn.commit()
        cov = freshness.metric_coverage(self.conn, "2026-12-04", "fc1", types=["bond"])
        self.assertEqual(cov["metric_as_of"], "2026-12-04")
        self.assertEqual(cov["current_pct"], 50.0)
        self.assertEqual(cov["lookahead_rows"], 10)

    def test_only_future_metric_is_reported_as_missing_not_current(self):
        self.conn.execute("UPDATE fund_metric SET end_date='2026-12-07'")
        self.conn.commit()
        cov = freshness.metric_coverage(self.conn, "2026-12-04", "fc1", types=["bond"])
        self.assertEqual(cov["current_pct"], 0.0)
        self.assertEqual(cov["missing"], 20)
        self.assertEqual(cov["lookahead_rows"], 20)
        self.assertIsNone(cov["metric_as_of"])

    def test_freeze_keeps_as_of_when_universe_grows(self):
        """metrics 之后 fuse 写入新基金：重算会退回 12-04，冻结值必须还是 12-07。"""
        for i in range(20):
            code = "C%03d" % i
            self._nav(code, "2026-12-07")
        self.conn.commit()
        pool = self._codes()
        ctx = runcontext.build(self.conn, self.cfg, "r1", "2026-12-08", ["bond"])
        self.assertEqual(ctx["nav_as_of"], "2026-12-07")
        # 模拟 fuse：新增 514 只只有 12-04 之前净值的基金
        for i in range(514):
            code = "N%03d" % i
            self.conn.execute("INSERT INTO fund(fcode, name, type_group, identity_status,"
                              " fund_status, estab_date, first_seen_date)"
                              " VALUES(?,?,?,?,?,?,?)",
                              (code, code, "bond", "ok", "active", "2015-01-01", "2026-12-08"))
            self._nav(code, "2026-12-04")
        self.conn.commit()
        drifted = freshness.assess(self.conn, business_date="2026-12-08", types=["bond"])
        self.assertEqual(drifted["nav"]["recomputed_effective_date"], "2026-12-04")
        frozen = freshness.assess(self.conn, business_date="2026-12-08", types=["bond"],
                                   universe=pool, freeze_as_of=ctx["nav_as_of"])
        self.assertEqual(frozen["as_of"], "2026-12-07")
        self.assertTrue(frozen["nav"]["as_of_frozen"])
        # 池内重算仍得 12-07，不产生漂移
        self.assertNotIn("as_of_frozen_drift", frozen["warnings"])
        # 若仍按 fund 全表重算（旧口径），则与冻结值冲突，必须显式报警而不是静默改写
        drifted_free = freshness.assess(self.conn, business_date="2026-12-08", types=["bond"],
                                        freeze_as_of=ctx["nav_as_of"])
        self.assertEqual(drifted_free["as_of"], "2026-12-07")
        self.assertEqual(drifted_free["nav"]["recomputed_effective_date"], "2026-12-04")
        self.assertIn("as_of_frozen_drift", drifted_free["warnings"])

    def test_metric_as_of_equals_screen_as_of_after_freeze(self):
        for i in range(20):
            self._nav("C%03d" % i, "2026-12-07")
        self.conn.execute("UPDATE fund_metric SET end_date='2026-12-07'")
        self.conn.commit()
        ctx = runcontext.build(self.conn, self.cfg, "r1", "2026-12-08", ["bond"])
        runcontext.record_metric_as_of(self.conn, "2026-12-08", ctx["nav_as_of"])
        saved = runcontext.load(self.conn, "2026-12-08")
        self.assertEqual(saved["metric_as_of"], saved["nav_as_of"])
        fresh = freshness.assess(self.conn, business_date="2026-12-08", types=["bond"],
                                 universe=ctx["scope"]["included"], freeze_as_of=ctx["nav_as_of"],
                                 formula_contract="fc1")
        self.assertEqual(fresh["as_of"], "2026-12-07")
        self.assertEqual(fresh["metric"]["metric_as_of"], "2026-12-07")
        self.assertEqual(fresh["metric"]["lookahead_rows"], 0)
        # 指标日 = 筛选日 → 不得触发 metric_lookahead
        cand = make_cand(fcode="C000", nav_last_date="2026-12-07", freshness_days=1,
                         metric_end_date="2026-12-07")
        layer, reasons = base_gate(cand, fresh["as_of"], 10)
        self.assertNotIn("metric_lookahead", reasons)
        self.assertEqual((layer, reasons), ("L5.5", []))
        # 旧口径（as_of=12-04）会把同一只基金判成 lookahead
        _, old_reasons = base_gate(dict(cand), "2026-12-04", 10)
        self.assertIn("metric_lookahead", old_reasons)

    def test_assess_without_freeze_still_recomputes(self):
        fresh = freshness.assess(self.conn, business_date="2026-12-08", types=["bond"])
        self.assertFalse(fresh["nav"]["as_of_frozen"])
        self.assertEqual(fresh["as_of"], "2026-12-04")


if __name__ == "__main__":
    unittest.main()
