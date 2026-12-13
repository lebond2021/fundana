"""F-50：策略证据必须对用户可见，且工程有效不等于策略有效。"""
import sqlite3
import unittest

from fundana import strategy_evidence as se


def _conn(matured: int = 0, cohorts: int = 1) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE forward_observation(obs_id TEXT PRIMARY KEY,"
                 " cohort_id TEXT, run_id TEXT, board TEXT, fcode TEXT,"
                 " horizon_days INTEGER, status TEXT, matured_at TEXT)")
    for i in range(matured):
        conn.execute("INSERT INTO forward_observation(obs_id, cohort_id, status)"
                     " VALUES(?, ?, 'matured')", ("o%d" % i, "c%d" % (i % cohorts)))
    return conn


class EvidenceLevelTest(unittest.TestCase):
    def test_no_matured_cohort_is_research_only(self):
        snap = se.snapshot(_conn(0))
        self.assertEqual(snap["evidence_level"], se.LEVEL_1)
        self.assertTrue(snap["research_only"])
        self.assertEqual(snap["verdict"], "INSUFFICIENT")
        self.assertEqual(snap["research"]["matured_cohorts"], 0)

    def test_forward_observations_do_not_promote_to_validated(self):
        # 有足够成熟前瞻队列也只是 LEVEL_2 —— 工程跑通不等于 IC 验收线通过
        snap = se.snapshot(_conn(4, cohorts=2))
        self.assertEqual(snap["evidence_level"], se.LEVEL_2)
        self.assertTrue(snap["research_only"])
        self.assertNotEqual(snap["verdict"], "VALIDATED")

    def test_single_matured_cohort_stays_level_1(self):
        # F-111：等级门限与验收线同源——1 个队列不足 min_matured_cohorts(=2)
        snap = se.snapshot(_conn(200, cohorts=1))
        self.assertEqual(snap["evidence_level"], se.LEVEL_1)
        self.assertEqual(snap["research"]["matured_cohorts"], 1)
        self.assertEqual(snap["research"]["matured_observations"], 200)

    def test_missing_table_degrades_to_level_1(self):
        conn = sqlite3.connect(":memory:")
        snap = se.snapshot(conn)
        self.assertEqual(snap["evidence_level"], se.LEVEL_1)
        self.assertEqual(snap["research"]["matured_cohorts"], 0)


class SnapshotContentTest(unittest.TestCase):
    def test_acceptance_and_limitations_are_explicit(self):
        snap = se.snapshot(_conn(0), formula_contract="fundana-risk-2026.12.1")
        self.assertEqual(snap["acceptance"]["dsr_min"], 0.95)
        self.assertEqual(snap["acceptance"]["min_matured_cohorts"], 2)
        self.assertEqual(snap["formula_contract"], "fundana-risk-2026.12.1")
        self.assertGreaterEqual(len(snap["limitations"]), 5)
        self.assertIn("研究", snap["disclaimer"])

    def test_research_numbers_match_reported_evidence(self):
        snap = se.snapshot(_conn(0))
        self.assertEqual(snap["research"]["rank_ic"], 0.3722)
        self.assertIsNone(snap["research"]["rank_ic_ci"])
        self.assertIsNone(snap["research"]["dsr"])
        self.assertEqual(snap["research"]["forward_cohorts"], 12)

    def test_strategy_version_defaults_to_screen_contract(self):
        from fundana.screen import thresholds as T
        snap = se.snapshot(_conn(0))
        self.assertEqual(snap["strategy_version"], T.SCREEN_CONTRACT)


if __name__ == "__main__":
    unittest.main()
