"""容差三档（pass / soft / mismatch）回归。

影子测试 audit/2026-12-api-audit/tolerance_shadow.py 的 R4 就是这里的三档：
    pass     abs <= 0.0005 or (rel <= 0.1% and abs <= 0.002)
    soft     落在旧容差内（abs <= 0.001 or rel <= 1%）但不在 pass 内
    mismatch 连旧容差都不满足
关键性质：pass ⊂ soft ∪ pass = 旧 pass，mismatch 集合与旧规则完全一致。
"""
import json
import tempfile
import unittest
from pathlib import Path

from fundana import db
from fundana.publish import gate
from fundana.validate import cross

STRICT = (0.0005, 0.001, 0.002)
ABS = 0.001
REL = 0.01


class StubCfg:
    def __init__(self, root: Path, validation=None):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"
        self._validation = validation

    def get(self, *keys, default=None):
        if self._validation is not None and keys and keys[0] == "validation":
            return self._validation
        return default


class CompareTierTest(unittest.TestCase):
    def test_strict_abs_hit_is_pass(self):
        self.assertEqual(cross.compare(1.0, 1.0004, ABS, REL, STRICT)[0], "pass")

    def test_between_strict_and_legacy_is_soft(self):
        # delta 0.0012 > 0.0005，rel 0.12% > 0.1%：严格档不通过，旧规则（rel<=1%）通过
        status, delta, _ = cross.compare(1.0, 1.0012, ABS, REL, STRICT)
        self.assertEqual(status, "soft")
        self.assertAlmostEqual(delta, 0.0012, places=9)
        self.assertEqual(cross.compare(1.0, 1.0012, ABS, REL)[0], "pass")

    def test_rel_hit_but_over_cap_is_soft(self):
        # 相对 0.025% 命中严格档的 0.1%，但绝对差 0.0025 超过 cap 0.002
        self.assertEqual(cross.compare(10.0, 10.0025, ABS, REL, STRICT)[0], "soft")

    def test_rel_strict_needs_abs_cap(self):
        # rel 0.08% 命中、abs 0.0016 <= 0.002 -> pass
        self.assertEqual(cross.compare(2.0, 2.0016, ABS, REL, STRICT)[0], "pass")
        # rel 0.4% 不命中严格档 -> soft（旧规则仍算 pass）
        self.assertEqual(cross.compare(2.0, 2.008, ABS, REL, STRICT)[0], "soft")
        self.assertEqual(cross.compare(2.0, 2.008, ABS, REL)[0], "pass")

    def test_beyond_legacy_is_mismatch(self):
        self.assertEqual(cross.compare(1.0, 1.02, ABS, REL, STRICT)[0], "mismatch")

    def test_missing_still_wins(self):
        self.assertEqual(cross.compare(None, 1.0, ABS, REL, STRICT), ("missing_a", None, None))

    def test_strict_pass_subset_of_legacy_pass(self):
        grid = [0.5, 1.0, 1.0002, 1.0005, 1.0012, 1.0025, 1.005, 1.02, 2.0,
                2.0016, 2.008, 10.0, 10.0025]
        for b in grid:
            for a in grid:
                strict = cross.compare(a, b, ABS, REL, STRICT)[0]
                legacy = cross.compare(a, b, ABS, REL)[0]
                if strict == "pass":
                    self.assertEqual(legacy, "pass", (a, b))
                if legacy == "mismatch":
                    self.assertEqual(strict, "mismatch", (a, b))

    def test_two_tiers_when_strict_disabled(self):
        statuses = {cross.compare(1.0, 1.0012, ABS, REL)[0],
                    cross.compare(1.0, 1.02, ABS, REL)[0]}
        self.assertEqual(statuses, {"pass", "mismatch"})


class TolConfigTest(unittest.TestCase):
    def test_default_strict_numbers(self):
        self.assertEqual(cross._tol(None)["nav_strict"], STRICT)

    def test_config_override(self):
        cfg = StubCfg(Path("."), {"nav_abs_strict": 0.0002, "nav_rel_strict": 0.0005,
                                  "nav_abs_strict_cap": 0.001})
        self.assertEqual(cross._tol(cfg)["nav_strict"], (0.0002, 0.0005, 0.001))

    def test_can_disable(self):
        cfg = StubCfg(Path("."), {"nav_strict_enabled": False})
        self.assertIsNone(cross._tol(cfg)["nav_strict"])

    def test_label_records_effective_rule(self):
        label = cross._tol_label(cross._tol(None))
        self.assertIn("nav_abs 0.0010", label)
        self.assertIn("pass_abs 0.0005", label)
        self.assertIn("pass_rel 0.0010", label)
        self.assertIn("pass_cap 0.0020", label)


class SoftRowTest(unittest.TestCase):
    """0.0008 的差在旧规则下算 pass，三档下必须是 soft，且不能进 mismatch。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)
        self.conn.execute("INSERT INTO fund(fcode, name, type_group, identity_status)"
                          " VALUES(?,?,?,?)", ("000003", "样本债基", "bond", "ok"))
        self.conn.execute(
            "INSERT INTO src_snapshot_status(business_date, observed_at, code, name, type_text,"
            " unit_nav, nav_date_md, purchase_status, redemption_status, raw_sha256)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("2026-11-02", "2026-11-02T08:00:00+08:00", "000003", "样本债基", "债券型-混合二级",
             "1.1452", "11-02", "开放申购", "开放赎回", "0" * 64))
        self.conn.execute(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source)"
            " VALUES(?,?,?,?,?,?)",
            ("000003", "2026-11-02", 1.1440, 1.30, 0.07, "em_b1"))
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_row_is_soft_not_pass(self):
        res = cross.check_daily(self.conn, "2026-11-02", self.cfg)
        self.assertEqual(res["soft"], 1)
        self.assertEqual(res["mismatch"], 0)
        row = self.conn.execute(
            "SELECT status, basis, delta_abs, tolerance, detail_json FROM nav_cross_check"
            " WHERE fcode=? AND field='unit_nav'", ("000003",)).fetchone()
        self.assertEqual(row["status"], "soft")
        self.assertEqual(row["basis"], "same_day")
        self.assertAlmostEqual(row["delta_abs"], 0.0012, places=9)
        # 生效规则写进每一行，事后能复现判定
        self.assertIn("pass_abs 0.0005", row["tolerance"])
        self.assertIsNotNone(row["detail_json"])
        self.assertEqual(json.loads(row["detail_json"])["basis"], "same_day")

    def test_summarize_counts_soft_in_denominator(self):
        cross.check_daily(self.conn, "2026-11-02", self.cfg)
        s = cross.summarize(self.conn, "2026-11-02")
        self.assertEqual(s["by_status"]["soft"], 1)
        self.assertEqual(s["comparable"], 1)
        self.assertEqual(s["mismatch"], 0)
        self.assertEqual(s["soft"], 1)
        self.assertEqual(s["mismatch_ratio"], 0.0)
        self.assertEqual(s["soft_ratio"], 1.0)
        self.assertEqual(s["same_source"]["soft"], 1)
        self.assertEqual(s["same_source"]["soft_ratio"], 1.0)

    def test_soft_disabled_by_config_becomes_pass(self):
        cfg = StubCfg(Path(self.tmp.name), {"nav_strict_enabled": False})
        res = cross.check_daily(self.conn, "2026-11-02", cfg)
        self.assertEqual(res["soft"], 0)
        row = self.conn.execute(
            "SELECT status FROM nav_cross_check WHERE fcode=? AND field='unit_nav'",
            ("000003",)).fetchone()
        self.assertEqual(row["status"], "pass")


class GateSoftBudgetTest(unittest.TestCase):
    def test_within_budget_passes(self):
        got = gate.tolerance_soft_check({"soft": 1, "soft_ratio": 0.01, "comparable": 100})
        self.assertEqual(got["code"], "validation_tolerance_soft")
        self.assertEqual(got["status"], "pass")

    def test_over_budget_warns_but_never_blocks(self):
        got = gate.tolerance_soft_check({"soft": 9, "soft_ratio": 0.09, "comparable": 100})
        self.assertEqual(got["status"], "warn")
        self.assertEqual(got["severity"], "warn")

    def test_budget_is_configurable(self):
        got = gate.tolerance_soft_check({"soft": 9, "soft_ratio": 0.09, "comparable": 100},
                                        {"soft_ratio_warn": 0.20})
        self.assertEqual(got["status"], "pass")

    def test_missing_ratio_does_not_crash(self):
        got = gate.tolerance_soft_check({"soft": 0, "soft_ratio": None, "comparable": 0})
        self.assertEqual(got["status"], "pass")


if __name__ == "__main__":
    unittest.main()
