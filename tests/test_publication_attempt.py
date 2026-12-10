"""P2-5：发布尝试流水（publication_attempt）。"""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fundana import db
from fundana.publish import attempt


class PublicationAttemptTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        # 0041 会 UPDATE run SET heartbeat_at=started_at，桩表必须有 started_at
        # 0041 会建 idx_run_status_started 并 UPDATE heartbeat_at=started_at，
        # 桩表补齐被索引/更新的列即可（真实表由 0001 迁移建）。
        self.conn.execute("CREATE TABLE run(run_id TEXT PRIMARY KEY, started_at TEXT,"
                          " status TEXT)")
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_migration_creates_table(self):
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(publication_attempt)")}
        self.assertTrue({"attempt_id", "run_id", "started_at", "finished_at", "status",
                         "generation", "revision_id", "stage", "detail"} <= cols)

    def test_start_then_finish_records_generation(self):
        aid = attempt.start(self.conn, "run-1")
        self.assertIsNotNone(aid)
        row = self.conn.execute("SELECT * FROM publication_attempt").fetchone()
        self.assertEqual(row["status"], "started")
        self.assertIsNone(row["finished_at"])
        attempt.finish(self.conn, aid, "committed", generation=7, revision_id="rev-1")
        row = self.conn.execute("SELECT * FROM publication_attempt").fetchone()
        self.assertEqual(row["status"], "committed")
        self.assertEqual(row["generation"], 7)
        self.assertEqual(row["revision_id"], "rev-1")
        self.assertIsNotNone(row["finished_at"])

    def test_finish_is_ignored_after_terminal_state(self):
        aid = attempt.start(self.conn, "run-1")
        attempt.finish(self.conn, aid, "failed", stage="publish", detail="boom")
        attempt.finish(self.conn, aid, "committed", generation=9)
        row = self.conn.execute("SELECT * FROM publication_attempt").fetchone()
        self.assertEqual(row["status"], "failed")
        self.assertIsNone(row["generation"])
        self.assertEqual(row["detail"], "boom")

    def test_recent_orders_newest_first(self):
        for i in range(3):
            aid = attempt.start(self.conn, "run-%d" % i)
            attempt.finish(self.conn, aid, "committed", generation=i + 1)
        rows = attempt.recent(self.conn, limit=2)
        self.assertEqual([r["run_id"] for r in rows], ["run-2", "run-1"])

    def test_missing_table_degrades_quietly(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        self.assertIsNone(attempt.start(conn, "run-x"))
        attempt.finish(conn, None, "committed")          # 不抛
        self.assertEqual(attempt.recent(conn), [])
        conn.close()


if __name__ == "__main__":
    unittest.main()
