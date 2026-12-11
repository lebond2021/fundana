"""Stage 6.11 / F-69：同日重复发布幂等（D-71）与同日修订的可追溯性。

四层要一起成立才算修好：
1. 实质内容相同 -> 不发（signature.should_skip，见 test_publish_signature）；
2. 实质内容变化 -> 允许同日修订，但 publication 必须记 supersedes + reason；
3. 同日修订的 forward cohort 不得当成新的独立预测样本；
4. force 不放行硬门禁（只跳过幂等判定）。
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fundana import db, forward
from importlib import import_module

# publish/__init__ 把 commit 这个"函数"导出到包命名空间，直接 from ... import commit
# 拿到的是函数而不是模块；这里显式取模块。
commit_mod = import_module("fundana.publish.commit")


class StubCfg:
    def __init__(self, root: Path):
        self.root = str(root)
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"
        self.sources = []
        self.config_hash = "hash-a"

    def get(self, *keys, default=None):
        if keys[:2] == ("publish", "commit_pointer"):
            return ".publication_current"
        return default


class PublicationRevisionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.cfg.report_root.mkdir(parents=True, exist_ok=True)
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _run(self, run_id="run-a", nav="2026-12-10"):
        self.conn.execute(
            "INSERT OR REPLACE INTO screen_run(run_id, business_date, nav_as_of, metric_as_of,"
            " profile, formula_contract, screen_contract, config_hash, code_version,"
            " universe_count, base_pass_count, context_id, batch_id)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, nav, nav, nav, "daily", "fundana-risk-2026.12.1",
             "fundana-screen-2026.11.9", "hash-a", "0.1.0", 100, 40, "ctx-" + run_id,
             "batch-" + run_id))
        self.conn.commit()

    def _built(self, rev_id="rev-1"):
        rev = self.cfg.report_root / "revisions" / rev_id
        rev.mkdir(parents=True, exist_ok=True)
        (rev / "validated.json").write_text("{}", encoding="utf-8")
        return {"revision_id": rev_id, "revision_path": str(rev),
                "manifest": {"files": ["a.json"], "gate": {"status": "ok"}}}

    def test_first_publication_has_no_revision_metadata(self):
        self._run()
        out = commit_mod.commit(self.cfg, self._built(), "run-a", self.conn)
        row = self.conn.execute(
            "SELECT generation, supersedes_publication_id, revision_reason FROM publication"
            " WHERE publication_id='rev-1'").fetchone()
        self.assertEqual(row[0], 1)
        self.assertIsNone(row[1])
        self.assertIsNone(row[2])
        self.assertIsNone(out["revision"])

    def test_same_day_revision_records_supersedes_and_reason(self):
        self._run()
        commit_mod.commit(self.cfg, self._built("rev-1"), "run-a", self.conn)
        self._run("run-b")
        out = commit_mod.commit(self.cfg, self._built("rev-2"), "run-b", self.conn,
                                revision={"supersedes": "rev-1",
                                          "reason": "nav_revision"})
        row = self.conn.execute(
            "SELECT generation, supersedes_publication_id, revision_reason FROM publication"
            " WHERE publication_id='rev-2'").fetchone()
        self.assertEqual(row[0], 2)
        self.assertEqual(row[1], "rev-1")
        self.assertEqual(row[2], "nav_revision")
        self.assertEqual(out["revision"], {"reason": "nav_revision", "supersedes": "rev-1"})
        # 历史行不被覆盖：rev-1 仍在，且不带修订元数据。
        old = self.conn.execute(
            "SELECT supersedes_publication_id FROM publication WHERE publication_id='rev-1'").fetchone()
        self.assertIsNone(old[0])

    def test_blocked_gate_still_wins_over_revision(self):
        from fundana.publish.gate import PublicationBlocked
        self._run()
        built = self._built()
        built["manifest"]["gate"] = {"status": "blocked"}
        with self.assertRaises(PublicationBlocked):
            commit_mod.commit(self.cfg, built, "run-a", self.conn,
                              revision={"supersedes": "rev-x", "reason": "nav_revision"})
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM publication").fetchone()[0], 0)


class ForwardCohortRevisionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)
        self.conn.execute("INSERT INTO fund_metric(fcode, period_days, formula_contract,"
                          " vol_dec, mdd_dec, end_date) VALUES('000003',365,"
                          "'fundana-risk-2026.12.1',0.8,-1.2,'2026-12-10')")
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _run(self, run_id, nav="2026-12-10"):
        self.conn.execute(
            "INSERT OR REPLACE INTO screen_run(run_id, business_date, nav_as_of, metric_as_of,"
            " profile, formula_contract, screen_contract, config_hash, code_version,"
            " universe_count, base_pass_count, context_id, batch_id)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, nav, nav, nav, "daily", "fundana-risk-2026.12.1",
             "fundana-screen-2026.11.9", "hash-a", "0.1.0", 100, 40, "ctx-" + run_id,
             "batch-" + run_id))
        self.conn.execute("INSERT OR REPLACE INTO screen_pick(run_id, board, rank, fcode,"
                          " formal_score) VALUES(?,?,?,?,?)",
                          (run_id, "bond_core", 1, "000003", 70.0))
        self.conn.commit()

    def test_second_cohort_same_business_date_is_revision(self):
        self._run("run-a")
        first = forward.create_cohort(self.conn, self.cfg, "run-a", business_date="2026-12-10")
        self._run("run-b")
        second = forward.create_cohort(self.conn, self.cfg, "run-b", business_date="2026-12-10")
        self.assertEqual(first["is_revision"], 0)
        self.assertEqual(second["is_revision"], 1)
        self.assertEqual(second["revision_of"], "run-a")
        rows = {r[0]: (r[1], r[2]) for r in self.conn.execute(
            "SELECT cohort_id, is_revision, revision_of FROM forward_cohort")}
        self.assertEqual(rows["run-a"], (0, None))
        self.assertEqual(rows["run-b"], (1, "run-a"))

    def test_summary_excludes_revision_cohorts_by_default(self):
        self._run("run-a")
        forward.create_cohort(self.conn, self.cfg, "run-a", business_date="2026-12-10")
        self._run("run-b")
        forward.create_cohort(self.conn, self.cfg, "run-b", business_date="2026-12-10")
        out = forward.summary(self.conn)
        self.assertEqual(out["cohorts"], 1)
        full = forward.summary(self.conn, include_revisions=True)
        self.assertEqual(full["cohorts"], 2)
        ids = {c["cohort_id"]: c["is_revision"] for c in forward.cohort_list(self.conn, limit=10)}
        self.assertEqual(ids, {"run-a": 0, "run-b": 1})

    def test_different_business_date_is_new_cohort(self):
        self._run("run-a")
        forward.create_cohort(self.conn, self.cfg, "run-a", business_date="2026-12-10")
        self._run("run-b", nav="2026-12-11")
        second = forward.create_cohort(self.conn, self.cfg, "run-b", business_date="2026-12-11")
        self.assertEqual(second["is_revision"], 0)


if __name__ == "__main__":
    unittest.main()
