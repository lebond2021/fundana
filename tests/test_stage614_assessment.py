"""Stage 6.14 §5.1：发布评估台账（reconstructed 与冻结事实分离）。"""
from __future__ import annotations

import sqlite3
import unittest
from unittest import mock

from fundana.publish import assessment as A

DDL = """
CREATE TABLE publication_assessment (
    assessment_id TEXT PRIMARY KEY, publication_id TEXT NOT NULL, run_id TEXT,
    assessed_at TEXT NOT NULL, basis TEXT NOT NULL, verdict TEXT NOT NULL,
    codes_json TEXT, evidence_id TEXT, target_nav_date TEXT, nav_as_of TEXT,
    business_date TEXT, coverage_pct REAL, due_pct REAL, legacy_pct REAL, notes TEXT);
"""

EVAL = {
    "policy_version": "coverage-policy-2026.12.2",
    "full_universe_size": 8742,
    "due_universe_size": 7932,
    "verified_due_covered": 7720,
    "exact_date_coverage": {"num": 7770, "den": 8742, "pct": 88.88},
    "legacy_coverage_90": {"num": 7770, "den": 8742, "pct": 88.88, "pass": False},
    "qualified": True,
    "blocked_by": [],
    "by_class": {"daily": {"n": 7818, "due": 7698, "due_covered": 7698}},
}


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(DDL)
    return conn


PUB = {"publication_id": "pub100", "run_id": "run100", "generation": 100,
       "nav_as_of": "2026-12-10", "metric_as_of": "2026-12-10",
       "business_date": "2026-12-10", "coverage_pct": 88.88,
       "coverage_qualified": 0, "coverage_evidence_id": None,
       "context_id": "ctx100", "universe_hash": "uh", "config_hash": "ch"}


class ReconstructTest(unittest.TestCase):
    def test_no_frozen_evidence_downgrades_qualified_to_incomplete(self):
        conn = _conn()
        with mock.patch.object(A.coverage_policy, "evaluate_day", return_value=EVAL):
            out = A.reconstruct(conn, object(), PUB)
        self.assertEqual(out["basis"], "reconstructed")
        self.assertEqual(out["verdict"], "incomplete")
        codes = [c["code"] for c in out["codes"]]
        self.assertIn("no_frozen_coverage_evidence", codes)
        self.assertEqual(out["coverage_pct"], 88.88)
        self.assertAlmostEqual(out["due_pct"], round(100.0 * 7720 / 7932, 4), places=4)
        self.assertEqual(out["notes"]["due_universe_size"], 7932)
        self.assertIn("不能替换冻结证据", out["notes"]["inputs_note"])

    def test_with_frozen_evidence_keeps_qualified(self):
        conn = _conn()
        pub = dict(PUB, coverage_evidence_id="ev1")
        with mock.patch.object(A.coverage_policy, "evaluate_day", return_value=EVAL):
            out = A.reconstruct(conn, object(), pub)
        self.assertEqual(out["verdict"], "qualified")
        self.assertNotIn("no_frozen_coverage_evidence", [c["code"] for c in out["codes"]])
        self.assertEqual(out["evidence_id"], "ev1")

    def test_unqualified_stays_unqualified(self):
        conn = _conn()
        ev = dict(EVAL, qualified=False, blocked_by=["due_coverage_below_97"])
        with mock.patch.object(A.coverage_policy, "evaluate_day", return_value=ev):
            out = A.reconstruct(conn, object(), dict(PUB, coverage_evidence_id="ev1"))
        self.assertEqual(out["verdict"], "unqualified")
        self.assertIn({"code": "blocked_by", "detail": "due_coverage_below_97"}, out["codes"])

    def test_stored_coverage_differs_is_flagged(self):
        conn = _conn()
        pub = dict(PUB, coverage_evidence_id="ev1", coverage_pct=91.5)
        with mock.patch.object(A.coverage_policy, "evaluate_day", return_value=EVAL):
            out = A.reconstruct(conn, object(), pub)
        hit = [c for c in out["codes"] if c["code"] == "stored_coverage_differs"]
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0]["detail"]["stored"], 91.5)

    def test_missing_target_date_returns_incomplete_without_recompute(self):
        conn = _conn()
        called = []
        with mock.patch.object(A.coverage_policy, "evaluate_day",
                               side_effect=lambda *a, **k: called.append(1) or EVAL):
            out = A.reconstruct(conn, object(), {"publication_id": "x", "run_id": "y"})
        self.assertEqual(out["verdict"], "incomplete")
        self.assertEqual([c["code"] for c in out["codes"]], ["missing_target_date"])
        self.assertEqual(called, [])

    def test_recompute_failure_is_recorded_not_raised(self):
        conn = _conn()
        with mock.patch.object(A.coverage_policy, "evaluate_day",
                               side_effect=RuntimeError("no such table: nav")):
            out = A.reconstruct(conn, object(), PUB)
        self.assertEqual(out["verdict"], "incomplete")
        code = out["codes"][0]
        self.assertEqual(code["code"], "recompute_failed")
        self.assertIn("no such table", code["detail"])


class RecordTest(unittest.TestCase):
    def test_record_then_latest_roundtrip(self):
        conn = _conn()
        with mock.patch.object(A.coverage_policy, "evaluate_day", return_value=EVAL):
            payload = A.reconstruct(conn, object(), PUB)
        aid = A.record(conn, payload)
        self.assertEqual(len(aid), 32)
        got = A.latest(conn, "pub100")
        self.assertEqual(got["assessment_id"], aid)
        self.assertEqual(got["basis"], "reconstructed")
        self.assertEqual(got["verdict"], "incomplete")
        self.assertEqual(got["notes"]["due_universe_size"], 7932)
        self.assertIn("no_frozen_coverage_evidence", [c["code"] for c in got["codes"]])

    def test_latest_picks_newest_assessed_at(self):
        conn = _conn()
        A.record(conn, {"publication_id": "pub100", "basis": "reconstructed",
                        "assessed_at": "2026-12-11T10:00:00+08:00", "verdict": "incomplete"})
        A.record(conn, {"publication_id": "pub100", "basis": "reconstructed",
                        "assessed_at": "2026-12-11T11:00:00+08:00", "verdict": "qualified"})
        self.assertEqual(A.latest(conn, "pub100")["verdict"], "qualified")

    def test_latest_unknown_publication_returns_none(self):
        self.assertIsNone(A.latest(_conn(), "nope"))


if __name__ == "__main__":
    unittest.main()
