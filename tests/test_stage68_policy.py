"""Stage 6.8 D-56：覆盖率双门禁的接管路径与门禁读数。

三个必须证明的点：
1) 旧 90% 选不出有效日、双门禁通过时，nav_as_of 由 policy 给出，且不倒退日期；
2) policy 不通过时保持 nav_as_of=None（交给 daily 走等待披露分支），绝不退回更旧日期；
3) 门禁对 policy 段只报数（num/den），历史 run 缺该段时明确 not_applicable。
"""
from __future__ import annotations

import json
import sqlite3
import unittest
from unittest import mock

from fundana import coverage_policy, runcontext
from fundana.publish import gate


def _scope(n=10):
    return {"universe": n, "universe_hash": "h" * 8, "screening_size": n - 2,
            "monitor_size": n + 5, "unknown_lifecycle": 1, "pending_size": 0,
            "stale_size": 0, "by_reason": {"included": n - 4, "lifecycle_liquidated": 4},
            "grace_days": 90, "max_stale_days": 365, "included": n - 4, "excluded": 4,
            "members": [{"fcode": "00000%d" % i, "included": True, "reason": "included",
                         "pool": "screening", "estab_date": None, "first_nav_date": None,
                         "last_nav_date": None, "nav_on_date": False,
                         "lifecycle_state": "active", "disclosure_expected": True}
                        for i in range(4)]}


def _report(effective=None, cov=None, by_date=None):
    return {"should_disclose": {"size": 10, "effective_date": effective,
                                "coverage_pct": cov, "covered": 9 if cov else 0,
                                "by_date": by_date or []},
            "new_funds": {"backfill_pct": 40.0}, "conflicts": [],
            "date_anomaly_pct": 1.0, "date_anomaly_num": 1, "date_anomaly_den": 100}


class DecideTest(unittest.TestCase):
    def test_no_candidate_returns_no_candidate_date(self):
        out = coverage_policy.decide(None, None, _report(), "2026-12-09", not_before="2026-12-09")
        self.assertFalse(out["qualified"])
        self.assertEqual(out["blocked_by"], ["no_candidate_date"])

    def test_not_before_filters_older_candidates(self):
        rep = _report(by_date=[{"date": "2026-12-08", "funds": 8000, "coverage_pct": 95.0},
                               {"date": "2026-12-04", "funds": 8259, "coverage_pct": 94.5}])
        out = coverage_policy.decide(None, None, rep, "2026-12-09", not_before="2026-12-09")
        self.assertEqual(out["blocked_by"], ["no_candidate_date"])
        self.assertIsNone(out["target_date"])

    def test_picks_newest_candidate_and_reports_numbers(self):
        rep = _report(by_date=[{"date": "2026-12-08", "funds": 7800, "coverage_pct": 89.6},
                               {"date": "2026-12-09", "funds": 7708, "coverage_pct": 88.17}])
        fake = {"qualified": True, "blocked_by": [], "full_universe_size": 8742,
                "due_universe_size": 7900, "verified_due_covered": 7774,
                "exact_date_coverage": {"num": 7708, "den": 8742, "pct": 88.17},
                "due_pass": True, "full_pass": True, "due_threshold": 0.97,
                "full_threshold": 0.88, "legacy_coverage_90": {"num": 7708, "den": 8742, "pct": 88.17}}
        with mock.patch.object(coverage_policy, "evaluate_date", return_value=fake):
            out = coverage_policy.decide(None, None, rep, "2026-12-09", not_before="2026-12-08")
        self.assertTrue(out["qualified"])
        self.assertEqual(out["target_date"], "2026-12-09")
        self.assertEqual(out["exact_date_coverage"]["num"], 7708)
        self.assertEqual(out["due_universe_size"], 7900)

    def test_evaluate_failure_never_qualifies(self):
        rep = _report(by_date=[{"date": "2026-12-09", "funds": 7708, "coverage_pct": 88.17}])
        with mock.patch.object(coverage_policy, "evaluate_date", side_effect=RuntimeError("boom")):
            out = coverage_policy.decide(None, None, rep, "2026-12-09")
        self.assertFalse(out["qualified"])
        self.assertEqual(out["blocked_by"], ["evaluate_failed"])
        self.assertIn("boom", out["reason"])


class RunContextPolicyTest(unittest.TestCase):
    def _conn(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        return conn

    def test_policy_takes_over_when_legacy_cannot_pick(self):
        conn = self._conn()
        rep = _report(by_date=[{"date": "2026-12-09", "funds": 7708, "coverage_pct": 88.17}])
        pol = {"qualified": True, "target_date": "2026-12-09",
               "exact_date_coverage": {"num": 7708, "den": 8742, "pct": 88.17},
               "blocked_by": []}
        with mock.patch.object(runcontext, "_compute_scope", return_value=_scope()), \
             mock.patch.object(runcontext.universe, "coverage_report", return_value=rep), \
             mock.patch.object(coverage_policy, "decide", return_value=pol):
            ctx = runcontext.build(conn, None, "run1", "2026-12-09", types=["bond"],
                                   not_before="2026-12-09")
        self.assertEqual(ctx["nav_as_of"], "2026-12-09")
        self.assertEqual(ctx["effective_basis"], "coverage_policy")
        self.assertEqual(ctx["coverage_pct"], 88.17)
        self.assertEqual(ctx["covered_on_as_of"], 7708)

    def test_policy_blocked_keeps_none_and_never_rolls_back(self):
        conn = self._conn()
        rep = _report(by_date=[{"date": "2026-12-09", "funds": 7708, "coverage_pct": 88.17}])
        pol = {"qualified": False, "target_date": "2026-12-09", "blocked_by": ["due_coverage_below_97"]}
        with mock.patch.object(runcontext, "_compute_scope", return_value=_scope()), \
             mock.patch.object(runcontext.universe, "coverage_report", return_value=rep), \
             mock.patch.object(coverage_policy, "decide", return_value=pol):
            ctx = runcontext.build(conn, None, "run2", "2026-12-09", types=["bond"],
                                   not_before="2026-12-09")
        self.assertIsNone(ctx["nav_as_of"])
        self.assertIsNone(ctx["effective_basis"])
        self.assertFalse(ctx["coverage_policy"]["qualified"])

    def test_legacy_path_records_policy_but_does_not_publish(self):
        conn = self._conn()
        rep = _report(effective="2026-12-04", cov=94.47,
                      by_date=[{"date": "2026-12-09", "funds": 7708, "coverage_pct": 88.17}])
        with mock.patch.object(runcontext, "_compute_scope", return_value=_scope()), \
             mock.patch.object(runcontext.universe, "coverage_report", return_value=rep), \
             mock.patch.object(coverage_policy, "decide",
                               return_value={"qualified": False, "target_date": "2026-12-09"}):
            ctx = runcontext.build(conn, None, "run3", "2026-12-09", types=["bond"])
        # Stage 6.12 / F-78：policy 明确不合格时不得再用 legacy 有效日发布。
        # 旧 94.47%（12-04）只作为历史读数保留在证据的 source_snapshot 里。
        self.assertIsNone(ctx["nav_as_of"])
        self.assertIsNone(ctx["effective_basis"])
        self.assertEqual(ctx["coverage_policy"]["target_date"], "2026-12-09")
        snap = ctx["coverage_evidence"]["source_snapshot"]
        self.assertEqual(snap["legacy_effective_date"], "2026-12-04")
        self.assertAlmostEqual(snap["legacy_coverage_pct"], 94.47, places=2)


class GateReadsPolicyTest(unittest.TestCase):
    def test_missing_policy_is_not_applicable(self):
        res = gate.coverage_policy_check({"pools_json": "{}"})
        self.assertEqual(res["status"], "not_applicable")

    def test_qualified_policy_reports_num_and_den(self):
        pol = {"policy_version": coverage_policy.POLICY_VERSION, "qualified": True,
               "target_date": "2026-12-09", "verified_due_covered": 7774,
               "due_universe_size": 7900, "due_threshold": 0.97, "full_threshold": 0.88,
               "exact_date_coverage": {"num": 7708, "den": 8742, "pct": 88.17},
               "legacy_coverage_90": {"num": 7708, "den": 8742, "pct": 88.17},
               "candidates": 3}
        res = gate.coverage_policy_check({"pools_json": json.dumps({"coverage_policy": pol}),
                                          "effective_basis": "coverage_policy"})
        self.assertEqual(res["status"], "pass")
        self.assertEqual(res["evidence"]["due"]["den"], 7900)
        self.assertEqual(res["evidence"]["full"]["num"], 7708)
        self.assertIn("98.41%", res["detail"])

    def test_blocked_policy_is_warn_not_silent(self):
        pol = {"qualified": False, "target_date": "2026-12-09",
               "blocked_by": ["due_coverage_below_97"], "reason": "到期 7500/7900"}
        res = gate.coverage_policy_check({"pools_json": json.dumps({"coverage_policy": pol})})
        self.assertEqual(res["status"], "warn")
        self.assertIn("due_coverage_below_97", res["evidence"]["blocked_by"])


class PublishGateTest(unittest.TestCase):
    """daily 的发布资格：Stage 6.10 §8.4 起由 policy mode 单独决定。

    legacy 档只认旧 90% 线；active_pilot 只认双门禁（旧线降级为读数）；
    formal 要求两条同时通过。任何一档都不允许"另一条线恰好通过"就放行。
    """

    def _ctx(self, legacy, policy):
        return {"coverage_report": {"should_disclose": {
            "publish_qualified": legacy, "publish_coverage_pct": 89.44}},
            "coverage_policy": policy}

    def test_legacy_pass_is_only_a_readout_in_pilot(self):
        from fundana import coverage_policy, daily
        ctx = self._ctx(True, {"qualified": False, "blocked_by": ["due_coverage_below_97"]})
        out = daily.publish_gate(ctx)
        self.assertFalse(out["allowed"])
        self.assertTrue(out["legacy_qualified"])
        self.assertIn("legacy_pass_not_accepted_in_pilot", out["blocked_by"])
        self.assertTrue(daily.publish_gate(ctx, mode=coverage_policy.MODE_LEGACY)["allowed"])

    def test_policy_rescues_legacy_failure(self):
        from fundana import daily
        out = daily.publish_gate(self._ctx(False, {"qualified": True,
                                                  "target_date": "2026-12-09"}))
        self.assertTrue(out["allowed"])
        self.assertFalse(out["legacy_qualified"])
        self.assertTrue(out["policy_qualified"])
        self.assertIn("legacy_failed_pilot_admits", out["notes"])

    def test_both_failing_keeps_waiting(self):
        from fundana import daily
        out = daily.publish_gate(self._ctx(False, {"qualified": False,
                                                  "blocked_by": ["full_coverage_below_88"]}))
        self.assertFalse(out["allowed"])
        self.assertEqual(out["policy_blocked_by"], ["full_coverage_below_88"])

    def test_formal_requires_both_lines(self):
        from fundana import coverage_policy, daily
        ok = daily.publish_gate(self._ctx(True, {"qualified": True}),
                                mode=coverage_policy.MODE_FORMAL)
        self.assertTrue(ok["allowed"])
        half = daily.publish_gate(self._ctx(True, {"qualified": False}),
                                  mode=coverage_policy.MODE_FORMAL)
        self.assertFalse(half["allowed"])
        self.assertIn("legacy_below_90", daily.publish_gate(
            self._ctx(False, {"qualified": True}),
            mode=coverage_policy.MODE_FORMAL)["blocked_by"])

    def test_missing_policy_section_blocks_pilot(self):
        """历史 run 没有 policy 段：试点档无法证明到期线达标 → 不放行。"""
        from fundana import coverage_policy, daily
        ctx = {"coverage_report": {"should_disclose": {"publish_qualified": True}}}
        out = daily.publish_gate(ctx)
        self.assertFalse(out["allowed"])
        self.assertFalse(out["policy_qualified"])
        self.assertTrue(daily.publish_gate(
            ctx, mode=coverage_policy.MODE_LEGACY)["allowed"])


if __name__ == "__main__":
    unittest.main()
