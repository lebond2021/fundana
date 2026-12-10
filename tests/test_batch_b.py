"""第五阶段 B 批：正式榜空榜盲区（B2 / F-12）。

2026-12-08 的隔离探针里 S4/S5 两个场景都放过了发布：
* S4：base_pass=0、formal=0，但 bond_watch 有 100 只 → guard.precheck ok=True
* S5：formal=0，但 bond_locked 结转 12 只      → guard.precheck ok=True
根因是 precheck 只在 sum(counts.values())==0 时才调 emptycheck，
非正式榜把"正式筛选没算出东西"这件事盖住了。这组用例锁死修复后的判据：
正式榜为空即拦，非正式榜再多也不算数。
"""
import json
import sqlite3
import unittest

from fundana.publish import emptycheck, guard
from fundana.screen import engine


class _Cfg:
    def get(self, section, default=None, **_kw):
        return default


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE screen_run(
        run_id TEXT PRIMARY KEY, business_date TEXT, nav_as_of TEXT, status TEXT,
        universe_count INTEGER, base_pass_count INTEGER, formal_count INTEGER,
        freshness_json TEXT)""")
    conn.execute("CREATE TABLE screen_pick(run_id TEXT, fcode TEXT, board TEXT)")
    conn.execute("CREATE TABLE screen_decision(run_id TEXT, reason_codes_json TEXT)")
    conn.execute("""CREATE TABLE publication(
        publication_id TEXT, run_id TEXT, generation INTEGER, revision_path TEXT,
        nav_as_of TEXT, metric_as_of TEXT)""")
    return conn


def _run(conn, run_id="R1", *, status="done", universe=8000, base_pass=0, formal=0,
         business_date="2026-12-08", nav_as_of="2026-12-07", reasons=()):
    conn.execute("INSERT INTO screen_run VALUES(?,?,?,?,?,?,?,?)",
                 (run_id, business_date, nav_as_of, status, universe, base_pass,
                  formal, json.dumps({})))
    for code in reasons:
        conn.execute("INSERT INTO screen_decision VALUES(?,?)",
                     (run_id, json.dumps([code])))


def _picks(conn, run_id, board, n, prefix=None):
    for i in range(n):
        conn.execute("INSERT INTO screen_pick VALUES(?,?,?)",
                     (run_id, "%s%03d" % (prefix or board[:3].upper(), i), board))


class TestFormalBoardBlindSpot(unittest.TestCase):
    def setUp(self):
        self.conn = _conn()
        self.cfg = _Cfg()

    def test_watch_only_does_not_mask_formal_zero(self):
        """S4：观察榜 100 只，正式榜 0 只 —— 必须拦。"""
        _run(self.conn, base_pass=0, formal=0)
        _picks(self.conn, "R1", "bond_watch", 100)
        res = guard.precheck(self.conn, self.cfg, "R1", as_of="2026-12-07")
        self.assertFalse(res["ok"])
        self.assertEqual(res["formal_total"], 0)
        self.assertEqual(res["counts"]["bond_watch"], 100)
        self.assertTrue(any("empty_boards" in p for p in res["problems"]), res["problems"])
        self.assertEqual(res["empty"]["class"], emptycheck.CRITERIA_EMPTY)
        self.assertEqual(res["empty"]["non_formal_picks"], 100)
        self.assertTrue(res["empty"]["legitimate_empty"])

    def test_locked_carryover_does_not_mask_formal_zero(self):
        """S5：锁定榜结转 12 只，正式榜 0 只 —— 必须拦。"""
        _run(self.conn, base_pass=40, formal=0)
        _picks(self.conn, "R1", "bond_locked", 12)
        res = guard.precheck(self.conn, self.cfg, "R1", as_of="2026-12-07")
        self.assertFalse(res["ok"])
        self.assertTrue(any("empty_boards" in p for p in res["problems"]), res["problems"])
        self.assertIn("12", res["empty"]["detail"])

    def test_all_boards_empty_still_blocked(self):
        _run(self.conn, base_pass=0, formal=0)
        res = guard.precheck(self.conn, self.cfg, "R1", as_of="2026-12-07")
        self.assertFalse(res["ok"])
        self.assertEqual(res["empty"]["picks"], 0)

    def test_formal_boards_present_passes(self):
        _run(self.conn, base_pass=60, formal=5)
        _picks(self.conn, "R1", "bond_stable", 3)
        _picks(self.conn, "R1", "bond_enhanced", 2)
        res = guard.precheck(self.conn, self.cfg, "R1", as_of="2026-12-07")
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["formal_total"], 5)
        self.assertIsNone(res["empty"])

    def test_single_formal_board_empty_is_warning_only(self):
        _run(self.conn, base_pass=30, formal=5)
        _picks(self.conn, "R1", "bond_enhanced", 5)
        res = guard.precheck(self.conn, self.cfg, "R1", as_of="2026-12-07")
        self.assertTrue(res["ok"], res["problems"])
        self.assertTrue(any("formal_board_empty[bond_stable]" in w for w in res["warnings"]),
                        res["warnings"])

    def test_formal_zero_with_failed_run_reports_compute_failed(self):
        _run(self.conn, status="running", formal=0)
        _picks(self.conn, "R1", "bond_watch", 7)
        res = guard.precheck(self.conn, self.cfg, "R1", as_of="2026-12-07")
        self.assertFalse(res["ok"])
        self.assertEqual(res["empty"]["class"], emptycheck.COMPUTE_FAILED)

    def test_formal_zero_with_lookahead_reports_context_inconsistent(self):
        _run(self.conn, formal=0, reasons=["metric_lookahead"] * 40)
        self.conn.execute("UPDATE screen_run SET freshness_json=? WHERE run_id='R1'",
                          (json.dumps({"metric": {"lookahead_rows": 6752}}),))
        _picks(self.conn, "R1", "bond_watch", 3)
        res = guard.precheck(self.conn, self.cfg, "R1", as_of="2026-12-07")
        self.assertFalse(res["ok"])
        self.assertEqual(res["empty"]["class"], emptycheck.CONTEXT_INCONSISTENT)

    def test_duplicate_warning_still_works_with_formal_zero(self):
        _run(self.conn, run_id="R0", base_pass=60, formal=4)
        _picks(self.conn, "R0", "bond_stable", 2)
        _picks(self.conn, "R0", "bond_enhanced", 2)
        self.conn.execute("INSERT INTO publication VALUES('P0','R0',7,'x','2026-12-07','2026-12-07')")
        _run(self.conn, run_id="R1", formal=0)
        _picks(self.conn, "R1", "bond_watch", 100)
        res = guard.precheck(self.conn, self.cfg, "R1", as_of="2026-12-07")
        self.assertFalse(res["ok"])


class TestClassifyFormalOnly(unittest.TestCase):
    def setUp(self):
        self.conn = _conn()
        self.cfg = _Cfg()

    def test_default_mode_keeps_old_semantics(self):
        _run(self.conn, base_pass=0, formal=0)
        _picks(self.conn, "R1", "bond_watch", 10)
        self.assertEqual(emptycheck.classify(self.conn, "R1", self.cfg)["class"],
                         emptycheck.OK)

    def test_formal_only_mode_sees_through_watch(self):
        _run(self.conn, base_pass=0, formal=0)
        _picks(self.conn, "R1", "bond_watch", 10)
        got = emptycheck.classify(self.conn, "R1", self.cfg, formal_only=True)
        self.assertEqual(got["class"], emptycheck.CRITERIA_EMPTY)
        self.assertEqual(got["formal_picks"], 0)
        self.assertEqual(got["non_formal_picks"], 10)
        self.assertTrue(got["formal_only"])

    def test_formal_only_ok_when_formal_present(self):
        _run(self.conn, base_pass=60, formal=4)
        _picks(self.conn, "R1", "bond_stable", 4)
        got = emptycheck.classify(self.conn, "R1", self.cfg, formal_only=True)
        self.assertEqual(got["class"], emptycheck.OK)
        self.assertEqual(got["formal_picks"], 4)


_BATCH_SCHEMA = """
CREATE TABLE screen_batch(batch_id TEXT PRIMARY KEY, profile TEXT NOT NULL,
  anchor_business_date TEXT NOT NULL, config_hash TEXT NOT NULL,
  formula_contract TEXT NOT NULL, screen_contract TEXT, frozen_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'frozen', note TEXT, baseline_run_id TEXT,
  freeze_status TEXT, freeze_detail_json TEXT);
CREATE TABLE screen_threshold(batch_id TEXT NOT NULL, scope TEXT NOT NULL,
  metric TEXT NOT NULL, enter_value REAL, exit_value REAL, n INTEGER,
  quantile REAL, created_at TEXT NOT NULL, PRIMARY KEY(batch_id, scope, metric));
"""

_FULL = {
    "n": 500, "composite_min": 70.0, "annual_min_pct": 2.5, "sharpe_min": 1.5,
    "sortino_min": 3.0, "calmar_min": 5.0, "non_negative_min_pct": 60.0,
    "fee_max_pct": 0.65, "composite_q70_raw": 66.0, "composite_floor": 62.0,
    "dynamic_inactive": False,
}


def _dyn(**over):
    g = dict(_FULL)
    g.update(over)
    return {"global": g, "by_style": {}}


class TestThresholdAvailability(unittest.TestCase):
    """B1 / F-07：阈值可用性不能靠"任意一个非空"来判。"""

    def test_full_thresholds_are_usable(self):
        got = engine.threshold_availability(_dyn())
        self.assertTrue(got["usable"])
        self.assertEqual(got["missing"], [])
        self.assertEqual(got["reason"], "ok")

    def test_empty_mother_is_unusable(self):
        got = engine.threshold_availability(_dyn(n=0, composite_min=None))
        self.assertFalse(got["usable"])
        self.assertEqual(got["reason"], "empty_mother")
        self.assertFalse(engine.usable_thresholds(_dyn(n=0, composite_min=None)))

    def test_partial_null_is_unusable_and_names_the_gap(self):
        got = engine.threshold_availability(_dyn(fee_max_pct=None, calmar_min=None))
        self.assertFalse(got["usable"])
        self.assertEqual(got["reason"], "missing_required_threshold")
        self.assertEqual(sorted(got["missing"]), ["calmar_min", "fee_max_pct"])
        self.assertFalse(engine.usable_thresholds(_dyn(fee_max_pct=None)))

    def test_metadata_only_is_not_usable(self):
        """n / composite_q70_raw / dynamic_inactive 非空不代表门槛可用。"""
        only_meta = {"n": 100, "composite_q70_raw": 55.0, "composite_floor": 62.0,
                     "dynamic_inactive": True}
        got = engine.threshold_availability({"global": only_meta, "by_style": {}})
        self.assertFalse(got["usable"])
        self.assertEqual(len(got["missing"]), 7)
        self.assertIn("dynamic_inactive", got["metadata_present"])

    def test_one_missing_threshold_blocks_the_gate(self):
        """缺 fee 阈值时，5/6 维通过也不得放行（旧行为被 k=5 吞掉）。"""
        checks = {"composite": {"pass": True, "reason": None}}
        for name in ("annual", "sharpe", "sortino", "calmar", "non_negative"):
            checks[name] = {"pass": True, "reason": None}
        checks["fee"] = {"pass": False, "reason": "threshold_unavailable",
                         "threshold_missing": True}
        ok, fails, n = engine.dynamic_gate(checks, "composite_and_k_of_n", 5)
        self.assertFalse(ok)
        self.assertEqual(fails, ["threshold_unavailable:fee"])
        self.assertEqual(n, 6)          # 7 维里 6 维"算过了"，但门槛仍然不通过

    def test_allow_missing_must_be_explicit(self):
        checks = {"composite": {"pass": True, "reason": None}}
        for name in ("annual", "sharpe", "sortino", "calmar", "non_negative"):
            checks[name] = {"pass": True, "reason": None}
        checks["fee"] = {"pass": False, "reason": "threshold_unavailable",
                         "threshold_missing": True}
        ok, fails, _ = engine.dynamic_gate(checks, "composite_and_k_of_n", 5,
                                           allow_missing=("fee",))
        self.assertTrue(ok)
        # 放行不等于"没发生"：失败项仍列出来，reason 里能查到这维缺阈值
        self.assertEqual(fails, ["fee"])

    def test_numeric_failure_still_tolerated_by_k(self):
        """没达标（不是没判）仍然按 k-of-n 容忍，别把规则改死。"""
        checks = {"composite": {"pass": True, "reason": None}}
        for name in ("annual", "sharpe", "sortino", "calmar"):
            checks[name] = {"pass": True, "reason": None}
        checks["non_negative"] = {"pass": False, "reason": "below_dynamic"}
        checks["fee"] = {"pass": False, "reason": "above_dynamic"}
        ok, fails, n = engine.dynamic_gate(checks, "composite_and_k_of_n", 4)
        self.assertTrue(ok)
        self.assertEqual(sorted(fails), ["fee", "non_negative"])
        self.assertEqual(n, 4)


class TestBatchConfigBinding(unittest.TestCase):
    """B1 / F-15：同一日期换了配置，不能复用上一套配置的冻结阈值。"""

    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_BATCH_SCHEMA)

    def tearDown(self):
        self.conn.close()

    def test_new_batch_keeps_base_id(self):
        self.assertEqual(engine.resolve_batch_id(self.conn, "daily-2026-12-07-v11", "h1"),
                         "daily-2026-12-07-v11")

    def test_same_config_reuses_batch(self):
        engine.freeze_thresholds(self.conn, "b1", _dyn(), "2026-12-07", "h1", "c1")
        self.assertEqual(engine.resolve_batch_id(self.conn, "b1", "h1"), "b1")
        self.assertIsNotNone(engine.load_frozen(self.conn, "b1", config_hash="h1"))

    def test_different_config_derives_new_batch(self):
        engine.freeze_thresholds(self.conn, "b1", _dyn(), "2026-12-07", "h1", "c1")
        alt = engine.resolve_batch_id(self.conn, "b1", "h2")
        self.assertEqual(alt, "b1-ch2")
        self.assertIsNone(engine.load_frozen(self.conn, "b1", config_hash="h2"))
        # 新配置自己固化一套，不覆盖旧批次
        engine.freeze_thresholds(self.conn, alt, _dyn(composite_min=75.0),
                                 "2026-12-07", "h2", "c1")
        self.assertEqual(engine.load_frozen(self.conn, "b1", config_hash="h1")
                         ["global"]["composite_min"], 70.0)
        self.assertEqual(engine.load_frozen(self.conn, alt, config_hash="h2")
                         ["global"]["composite_min"], 75.0)

    def test_derived_batch_is_stable_across_runs(self):
        engine.freeze_thresholds(self.conn, "b1", _dyn(), "2026-12-07", "h1", "c1")
        first = engine.resolve_batch_id(self.conn, "b1", "h2")
        engine.freeze_thresholds(self.conn, first, _dyn(), "2026-12-07", "h2", "c1")
        self.assertEqual(engine.resolve_batch_id(self.conn, "b1", "h2"), first)

    def test_freeze_skipped_is_persisted(self):
        avail = engine.threshold_availability(_dyn(n=0, composite_min=None))
        engine.record_freeze_skipped(self.conn, "b2", avail, "2026-12-07", "h1", "c1")
        row = self.conn.execute("SELECT status, freeze_status, freeze_detail_json, note"
                                " FROM screen_batch WHERE batch_id='b2'").fetchone()
        self.assertEqual(row["freeze_status"], "skipped")
        self.assertEqual(row["status"], "skipped")
        self.assertIn("empty_mother", row["note"])
        detail = json.loads(row["freeze_detail_json"])
        self.assertEqual(detail["reason"], "empty_mother")
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) c FROM screen_threshold WHERE batch_id='b2'").fetchone()["c"], 0)

    def test_freeze_success_clears_skipped_marker(self):
        avail = engine.threshold_availability(_dyn(n=0, composite_min=None))
        engine.record_freeze_skipped(self.conn, "b3", avail, "2026-12-07", "h1", "c1")
        engine.freeze_thresholds(self.conn, "b3", _dyn(), "2026-12-07", "h1", "c1")
        row = self.conn.execute("SELECT status, freeze_status FROM screen_batch"
                                " WHERE batch_id='b3'").fetchone()
        self.assertEqual(row["freeze_status"], "frozen")
        self.assertEqual(row["status"], "frozen")


if __name__ == "__main__":
    unittest.main()
