"""F-35：publication generation 必须取 DB 与 state 的最大值，不能只信 reports 卷。"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fundana.publish.commit import commit as commit_fn
from fundana.publish.verify import PublicationError


class FakeCfg:
    def __init__(self, root: Path):
        self.root = root
        self.report_root = str(root)

    def get(self, section, key, default=None):
        return default


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE publication(
            publication_id TEXT PRIMARY KEY, run_id TEXT, generation INTEGER,
            created_at TEXT, revision_path TEXT, manifest_sha256 TEXT, status TEXT,
            screen_contract TEXT, formula_contract TEXT, nav_as_of TEXT,
            metric_as_of TEXT, context_id TEXT);
        CREATE TABLE screen_run(
            run_id TEXT PRIMARY KEY, nav_as_of TEXT, metric_as_of TEXT,
            screen_contract TEXT, formula_contract TEXT, context_id TEXT,
            status TEXT);
    """)
    return conn


class GenerationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.rev = self.root / "runs" / "r1" / "revisions" / "rev1"
        self.rev.mkdir(parents=True)
        (self.rev / "validated.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
        self.conn = _conn()
        self.conn.execute(
            "INSERT INTO screen_run(run_id, nav_as_of, metric_as_of, status)"
            " VALUES('r1','2026-12-08','2026-12-08','done')")
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _built(self):
        return {"revision_path": str(self.rev), "revision_id": "rev1",
                "manifest": {"files": ["a.json"], "gate": {"status": "warning"}}}

    def _state(self, generation):
        (self.root / "publication_state.json").write_text(
            json.dumps({"generation": generation, "publication_id": "old"}),
            encoding="utf-8")

    def test_empty_reports_volume_blocks_by_default(self):
        """Stage 6.3 §七：DB 有历史、reports 卷连 state 和指针都没有 → 默认阻断。"""
        self.conn.execute(
            "INSERT INTO publication(publication_id, run_id, generation, status, nav_as_of)"
            " VALUES('p94','old',94,'committed','2026-12-07')")
        self.conn.commit()
        with self.assertRaises(PublicationError) as ctx:
            commit_fn(FakeCfg(self.root), self._built(), "r1", self.conn)
        self.assertIn("reports_state_missing", str(ctx.exception))
        self.assertIsNone(self.conn.execute(
            "SELECT 1 FROM publication WHERE publication_id='rev1'").fetchone())

    def test_pointer_alone_is_a_legitimate_rebuild(self):
        """state 丢了但指针还在 → 历史可定位，允许重建 state 并继续 +1。"""
        pointer = self.root / ".publication_current"
        pointer.write_text("runs/r1/revisions/rev1\n", encoding="utf-8")
        self.conn.execute(
            "INSERT INTO publication(publication_id, run_id, generation, status, nav_as_of)"
            " VALUES('p94','old',94,'committed','2026-12-07')")
        self.conn.commit()
        out = commit_fn(FakeCfg(self.root), self._built(), "r1", self.conn)
        self.assertEqual(out["generation"], 95)

    def test_db_history_wins_over_empty_state(self):
        """人工确认重建（FUNDANA_ALLOW_REPORTS_REBUILD=1）时写 95，而不是 1。"""
        self.conn.execute(
            "INSERT INTO publication(publication_id, run_id, generation, status, nav_as_of)"
            " VALUES('p94','old',94,'committed','2026-12-07')")
        self.conn.commit()
        os.environ["FUNDANA_ALLOW_REPORTS_REBUILD"] = "1"
        try:
            out = commit_fn(FakeCfg(self.root), self._built(), "r1", self.conn)
        finally:
            os.environ.pop("FUNDANA_ALLOW_REPORTS_REBUILD", None)
        self.assertEqual(out["generation"], 95)
        self.assertEqual(out["generation_source"], "db")
        self.assertTrue(out["state_generation_gap"])
        row = self.conn.execute(
            "SELECT generation FROM publication WHERE publication_id='rev1'").fetchone()
        self.assertEqual(int(row[0]), 95)
        state = json.loads((self.root / "publication_state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["generation"], 95)

    def test_state_and_db_agree(self):
        self._state(7)
        self.conn.execute(
            "INSERT INTO publication(publication_id, run_id, generation, status, nav_as_of)"
            " VALUES('p7','old',7,'committed','2026-12-07')")
        self.conn.commit()
        out = commit_fn(FakeCfg(self.root), self._built(), "r1", self.conn)
        self.assertEqual(out["generation"], 8)
        self.assertFalse(out["state_generation_gap"])

    def test_state_ahead_of_db_blocks_by_default(self):
        """§五：两侧都在却不一致 → 先停，不许用取最大值把错配掩盖成正常 +1。"""
        self._state(9)
        self.conn.execute(
            "INSERT INTO publication(publication_id, run_id, generation, status, nav_as_of)"
            " VALUES('p3','old',3,'committed','2026-12-07')")
        self.conn.commit()
        with self.assertRaises(PublicationError) as ctx:
            commit_fn(FakeCfg(self.root), self._built(), "r1", self.conn)
        self.assertIn("generation_state_mismatch", str(ctx.exception))
        # 没有写进库，也没有写 state
        self.assertIsNone(self.conn.execute(
            "SELECT 1 FROM publication WHERE publication_id='rev1'").fetchone())
        self.assertEqual(json.loads((self.root / "publication_state.json")
                                    .read_text(encoding="utf-8"))["generation"], 9)

    def test_state_ahead_of_db_can_be_released_explicitly(self):
        """确认现场后可用 FUNDANA_ALLOW_GENERATION_GAP=1 放行，并按 state 递增。"""
        self._state(9)
        self.conn.execute(
            "INSERT INTO publication(publication_id, run_id, generation, status, nav_as_of)"
            " VALUES('p3','old',3,'committed','2026-12-07')")
        self.conn.commit()
        os.environ["FUNDANA_ALLOW_GENERATION_GAP"] = "1"
        try:
            out = commit_fn(FakeCfg(self.root), self._built(), "r1", self.conn)
        finally:
            os.environ.pop("FUNDANA_ALLOW_GENERATION_GAP", None)
        self.assertEqual(out["generation"], 10)
        self.assertEqual(out["generation_source"], "state")
        self.assertEqual(out["generation_gap"], {"db": 3, "state": 9, "allowed": True})


if __name__ == "__main__":
    unittest.main()
