"""空榜归因（P1-02）：系统异常空榜 vs 正常业务空榜。"""
from __future__ import annotations

import json
import sqlite3
import unittest

from fundana.publish import emptycheck


class StubCfg:
    def get(self, *keys, default=None):
        if keys[:1] == ("quality",):
            return {"nav_age_limit_days": 10}
        return default


SCHEMA = """
CREATE TABLE screen_run(run_id TEXT PRIMARY KEY, business_date TEXT, nav_as_of TEXT,
  universe_count INTEGER, base_pass_count INTEGER, formal_count INTEGER, status TEXT,
  freshness_json TEXT);
CREATE TABLE screen_decision(run_id TEXT, fcode TEXT, reason_codes_json TEXT);
CREATE TABLE screen_pick(run_id TEXT, board TEXT, fcode TEXT);
"""


class EmptyCheckTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.cfg = StubCfg()

    def tearDown(self):
        self.conn.close()

    def _run(self, run_id="r1", business_date="2026-12-08", nav_as_of="2026-12-07",
             universe=8000, base_pass=0, formal=0, status="done", fresh=None):
        self.conn.execute(
            "INSERT INTO screen_run VALUES(?,?,?,?,?,?,?,?)",
            (run_id, business_date, nav_as_of, universe, base_pass, formal, status,
             json.dumps(fresh or {})))

    def _decisions(self, run_id, codes, n=1):
        for i in range(n):
            self.conn.execute("INSERT INTO screen_decision VALUES(?,?,?)",
                              (run_id, "%06d" % i, json.dumps(codes)))

    def _pick(self, run_id, board="bond_stable"):
        self.conn.execute("INSERT INTO screen_pick VALUES(?,?,?)", (run_id, board, "000001"))

    def test_ok_when_board_not_empty(self):
        self._run(base_pass=100, formal=20)
        self._pick("r1")
        res = emptycheck.classify(self.conn, "r1", self.cfg)
        self.assertEqual(res["class"], emptycheck.OK)
        self.assertTrue(res["publishable"])

    def test_missing_run_is_compute_failed(self):
        res = emptycheck.classify(self.conn, "nope", self.cfg)
        self.assertEqual(res["class"], emptycheck.COMPUTE_FAILED)
        self.assertFalse(res["publishable"])

    def test_failed_status_is_compute_failed(self):
        self._run(status="failed")
        self.assertEqual(emptycheck.classify(self.conn, "r1", self.cfg)["class"],
                         emptycheck.COMPUTE_FAILED)

    def test_zero_universe_is_collapsed(self):
        self._run(universe=0)
        self.assertEqual(emptycheck.classify(self.conn, "r1", self.cfg)["class"],
                         emptycheck.UNIVERSE_COLLAPSED)

    def test_universe_collapse_against_baseline(self):
        for i, bd in enumerate(("2026-12-01", "2026-12-02", "2026-12-03")):
            self._run(run_id="old%d" % i, business_date=bd, universe=8000,
                      base_pass=3000, formal=100)
        self._run(universe=3000)
        res = emptycheck.classify(self.conn, "r1", self.cfg)
        self.assertEqual(res["class"], emptycheck.UNIVERSE_COLLAPSED)
        self.assertIn("50%", res["detail"])

    def test_stale_as_of(self):
        self._run(nav_as_of="2026-11-20", universe=8000)
        self.assertEqual(emptycheck.classify(self.conn, "r1", self.cfg)["class"],
                         emptycheck.STALE_AS_OF)

    def test_metric_lookahead_is_context_inconsistent(self):
        # 2026-12-08 现场：7,492 只被 metric_lookahead 拒掉，指标算到 12-07、筛选按 12-04。
        self._run(fresh={"metric": {"lookahead_rows": 7492}})
        self._decisions("r1", ["metric_lookahead"], n=7492)
        res = emptycheck.classify(self.conn, "r1", self.cfg)
        self.assertEqual(res["class"], emptycheck.CONTEXT_INCONSISTENT)
        self.assertFalse(res["publishable"])
        self.assertFalse(res["legitimate_empty"])
        self.assertIn("lookahead_rows=7492", res["detail"])

    def test_data_reasons_are_data_insufficient(self):
        self._run(universe=8000)
        self._decisions("r1", ["no_nav"], n=6000)
        self._decisions("r1", ["estab_date_missing"], n=10)
        self.assertEqual(emptycheck.classify(self.conn, "r1", self.cfg)["class"],
                         emptycheck.DATA_INSUFFICIENT)

    def test_business_rules_are_legitimate_empty(self):
        self._run(universe=8000)
        self._decisions("r1", ["rank_below_cut"], n=500)
        res = emptycheck.classify(self.conn, "r1", self.cfg)
        self.assertEqual(res["class"], emptycheck.CRITERIA_EMPTY)
        self.assertTrue(res["legitimate_empty"])
        self.assertFalse(res["publishable"])  # 合法空榜仍然不发布

    def test_formal_zero_with_base_pass_is_criteria_empty(self):
        self._run(base_pass=3074, formal=0, universe=8245)
        self._decisions("r1", ["rank_below_cut"], n=100)
        self.assertEqual(emptycheck.classify(self.conn, "r1", self.cfg)["class"],
                         emptycheck.CRITERIA_EMPTY)

    def test_formal_positive_without_picks_is_board_anomaly(self):
        self._run(base_pass=3074, formal=48, universe=8245)
        self._decisions("r1", ["rank_below_cut"], n=100)
        self.assertEqual(emptycheck.classify(self.conn, "r1", self.cfg)["class"],
                         emptycheck.BOARD_ANOMALY)

    def test_dominant_reasons_reported(self):
        self._run()
        self._decisions("r1", ["metric_lookahead", "no_1y_metrics"], n=3)
        res = emptycheck.classify(self.conn, "r1", self.cfg)
        self.assertEqual(res["dominant_reasons"][0], ("metric_lookahead", 3))


if __name__ == "__main__":
    unittest.main()
