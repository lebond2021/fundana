"""F-94 公司行为缺失发现队列：只推理、不改收益、状态可追溯。"""
from __future__ import annotations

import sqlite3
import unittest

from fundana import actiongap


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL, acc_nav REAL,
            date_evidence TEXT);
        CREATE TABLE fund_corporate_action(fcode TEXT, event_type TEXT, ex_date TEXT,
            cash_per_unit REAL);
        CREATE TABLE corporate_action_gap(gap_id TEXT PRIMARY KEY, fcode TEXT, date TEXT,
            prev_date TEXT, candidate_ex_date TEXT, signal TEXT, raw_value REAL,
            raw_unit TEXT, nav_change REAL, acc_change REAL, implied_amount REAL,
            amount_unknown INTEGER, source TEXT, raw_sha256 TEXT, observed_at TEXT,
            available_at TEXT, priority INTEGER, attempts INTEGER, status TEXT,
            event_id TEXT, note TEXT, revision INTEGER, created_at TEXT, updated_at TEXT,
            UNIQUE(fcode, date, signal));
        CREATE TABLE corporate_action_gap_revision(gap_id TEXT, revision INTEGER,
            status TEXT, amount_unknown INTEGER, event_id TEXT, note TEXT, actor TEXT,
            created_at TEXT, PRIMARY KEY(gap_id, revision));
    """)
    return conn


def _nav(conn, fcode, day, unit, acc):
    conn.execute("INSERT INTO fund_nav_daily VALUES(?,?,?,?,NULL)", (fcode, day, unit, acc))


class DetectTest(unittest.TestCase):
    def setUp(self):
        self.conn = _conn()

    def test_acc_divergence_creates_gap(self):
        # 单位净值涨 0.001，累计净值涨 0.021 → 隐含每份分红 0.02
        _nav(self.conn, "A1", "2026-12-09", 1.000, 1.500)
        _nav(self.conn, "A1", "2026-12-10", 1.001, 1.521)
        gaps = actiongap.detect(self.conn, codes=["A1"], as_of="2026-12-10")
        self.assertEqual(len(gaps), 1)
        g = gaps[0]
        self.assertEqual(g["signal"], "acc_divergence")
        self.assertAlmostEqual(g["implied_amount"], 0.020, places=6)
        self.assertEqual(g["amount_unknown"], 0)
        self.assertEqual(g["candidate_ex_date"], "2026-12-10")

    def test_registered_event_is_not_a_gap(self):
        _nav(self.conn, "A1", "2026-12-09", 1.000, 1.500)
        _nav(self.conn, "A1", "2026-12-10", 1.001, 1.521)
        self.conn.execute("INSERT INTO fund_corporate_action VALUES('A1','dividend',"
                          "'2026-12-10',0.02)")
        self.assertEqual(actiongap.detect(self.conn, codes=["A1"], as_of="2026-12-10"), [])

    def test_split_jump_detected_with_unknown_amount(self):
        # 单位净值砍半、累计净值几乎不动 → 份额折算
        _nav(self.conn, "B2", "2026-12-09", 1.000, 2.000)
        _nav(self.conn, "B2", "2026-12-10", 0.500, 2.001)
        gaps = actiongap.detect(self.conn, codes=["B2"], as_of="2026-12-10")
        self.assertEqual([g["signal"] for g in gaps], ["split_jump"])
        self.assertEqual(gaps[0]["amount_unknown"], 1)
        self.assertIsNone(gaps[0]["implied_amount"])

    def test_noise_does_not_create_gap(self):
        _nav(self.conn, "C3", "2026-12-09", 1.0000, 1.5000)
        _nav(self.conn, "C3", "2026-12-10", 1.0005, 1.5009)
        self.assertEqual(actiongap.detect(self.conn, codes=["C3"], as_of="2026-12-10"), [])

    def test_limit_is_capped(self):
        for i in range(60):
            _nav(self.conn, "D%d" % i, "2026-12-09", 1.0, 1.2)
            _nav(self.conn, "D%d" % i, "2026-12-10", 1.001, 1.221)
        gaps = actiongap.detect(self.conn, codes=["D%d" % i for i in range(60)],
                                as_of="2026-12-10", limit=99)
        self.assertEqual(len(gaps), 50)


class RecordResolveTest(unittest.TestCase):
    def setUp(self):
        self.conn = _conn()
        _nav(self.conn, "A1", "2026-12-09", 1.000, 1.500)
        _nav(self.conn, "A1", "2026-12-10", 1.001, 1.521)
        self.gaps = actiongap.detect(self.conn, codes=["A1"], as_of="2026-12-10")

    def test_record_is_idempotent(self):
        first = actiongap.record(self.conn, self.gaps, observed_at="2026-12-10T22:00:00")
        self.assertEqual(first["inserted"], 1)
        again = actiongap.record(self.conn, self.gaps, observed_at="2026-12-11T22:00:00")
        self.assertEqual(again["inserted"], 0)
        self.assertEqual(again["repeated"], 1)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM corporate_action_gap").fetchone()[0], 1)
        self.assertEqual(self.conn.execute(
            "SELECT attempts FROM corporate_action_gap").fetchone()[0], 1)

    def test_final_status_is_not_overwritten(self):
        actiongap.record(self.conn, self.gaps, observed_at="2026-12-10T22:00:00")
        gid = self.gaps[0]["gap_id"]
        actiongap.resolve(self.conn, gid, "not_event", note="供应商确认无分红",
                          at="2026-12-11T09:00:00")
        stats = actiongap.record(self.conn, self.gaps, observed_at="2026-12-11T22:00:00")
        self.assertEqual(stats["skipped_final"], 1)
        row = self.conn.execute("SELECT status, revision FROM corporate_action_gap"
                                " WHERE gap_id=?", (gid,)).fetchone()
        self.assertEqual((row[0], row[1]), ("not_event", 2))

    def test_resolve_keeps_revisions(self):
        actiongap.record(self.conn, self.gaps, observed_at="2026-12-10T22:00:00")
        gid = self.gaps[0]["gap_id"]
        actiongap.resolve(self.conn, gid, "insufficient_evidence", note="只看到一天",
                          at="2026-12-11T09:00:00")
        actiongap.resolve(self.conn, gid, "confirmed_event", event_id="ev1",
                          at="2026-12-11T10:00:00")
        rows = self.conn.execute("SELECT revision, status FROM corporate_action_gap_revision"
                                 " WHERE gap_id=? ORDER BY revision", (gid,)).fetchall()
        self.assertEqual([(r[0], r[1]) for r in rows],
                         [(1, "detected"), (2, "insufficient_evidence"),
                          (3, "confirmed_event")])
        self.assertEqual(self.conn.execute(
            "SELECT amount_unknown FROM corporate_action_gap").fetchone()[0], 0)

    def test_unknown_status_rejected(self):
        actiongap.record(self.conn, self.gaps, observed_at="2026-12-10T22:00:00")
        with self.assertRaises(ValueError):
            actiongap.resolve(self.conn, self.gaps[0]["gap_id"], "done")

    def test_summary_counts(self):
        actiongap.record(self.conn, self.gaps, observed_at="2026-12-10T22:00:00")
        s = actiongap.summary(self.conn)
        self.assertEqual(s["total"], 1)
        self.assertEqual(s["by_status"], {"detected": 1})
        self.assertEqual(s["by_signal"], {"acc_divergence": 1})
        self.assertIn("不参与", s["note"])
