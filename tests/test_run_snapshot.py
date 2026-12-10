"""A4 / F-03：运行快照不可变（0046 run_context_v2 + universe_scope_v2）。

第四阶段的 S1～S8 是隔离库探针，探针跑完就没了；这里把它们变成可重复的回归：
  S1 发布后建新上下文 → 旧上下文与 screen_run 绑定不被抹
  S2 同日多次 force → 多行并存，不再 INSERT OR REPLACE 只剩一行
  S3 成功轮之后来一次失败轮 → latest_published 仍指向已发布那份
  S4 池成员按 context 冻结 → 后来补的净值不会改写历史快照
  S6 并发交错 → context 与 screen_run 一对一，不能混搭
  S7 未完成轮不能顶替已发布上下文
  S8 无有效净值日 → nav_as_of 为 None，绝不回退成任务日
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fundana import db, runcontext


class StubCfg:
    def __init__(self, root: Path, universe: dict | None = None):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"
        self._universe = universe or {}

    def get(self, *keys, default=None):
        if keys[:1] == ("universe",):
            return self._universe
        return default


class SnapshotBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _fund(self, code, **kw):
        cols = {"fcode": code, "name": code, "type_group": "bond", "identity_status": "ok",
                "fund_status": "active", "estab_date": "2015-01-01",
                "first_seen_date": "2020-01-01"}
        cols.update(kw)
        self.conn.execute("INSERT INTO fund(%s) VALUES(%s)"
                          % (",".join(cols), ",".join("?" * len(cols))),
                          tuple(cols.values()))

    def _nav(self, code, d, v=1.0):
        self.conn.execute(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source)"
            " VALUES(?,?,?,?,?,?)", (code, d, v, v, 0.0, "em_b1"))

    def _screen(self, run_id, business_date, nav_as_of, status="success"):
        self.conn.execute(
            "INSERT INTO screen_run(run_id, business_date, nav_as_of, status, profile,"
            " config_hash, code_version, formula_contract, created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (run_id, business_date, nav_as_of, status, "bond_v1", "cfg-1", "0.1.0", "f1",
             db.now_iso()))

    def _publish(self, publication_id, run_id, generation, context_id, status="committed"):
        self.conn.execute(
            "INSERT INTO publication(publication_id, run_id, generation, created_at,"
            " revision_path, manifest_sha256, status, screen_contract, formula_contract,"
            " nav_as_of, metric_as_of, context_id)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (publication_id, run_id, generation, db.now_iso(), "runs/x/revisions/y",
             "0" * 64, status, "c1", "f1", "2026-12-07", "2026-12-07", context_id))

    def _seed(self, n=4, nav_date="2026-12-07"):
        for i in range(n):
            self._fund("F%02d" % i)
            self._nav("F%02d" % i, nav_date)
        self.conn.commit()


class ImmutabilityTest(SnapshotBase):
    def test_same_day_two_runs_keep_both_contexts(self):
        """S2：同日两轮必须两行，不是覆盖。"""
        self._seed()
        c1 = runcontext.build(self.conn, self.cfg, "run-1", "2026-12-08", ["bond"])
        c2 = runcontext.build(self.conn, self.cfg, "run-2", "2026-12-08", ["bond"])
        self.assertNotEqual(c1["context_id"], c2["context_id"])
        rows = self.conn.execute(
            "SELECT context_id, run_id, nav_as_of FROM run_context_v2"
            " WHERE business_date='2026-12-08' ORDER BY created_at, rowid").fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual([r["run_id"] for r in rows], ["run-1", "run-2"])
        # 按 run 精确读，两轮各自读到自己那份
        self.assertEqual(runcontext.load_by_run(self.conn, "run-1")["context_id"],
                         c1["context_id"])
        self.assertEqual(runcontext.load_by_run(self.conn, "run-2")["context_id"],
                         c2["context_id"])
        # load(bd) 才允许拿"最新一份"
        self.assertEqual(runcontext.load(self.conn, "2026-12-08")["context_id"],
                         c2["context_id"])

    def test_rebuild_same_run_id_is_idempotent(self):
        """同一 run_id 重复 build 不产生第二行（daily 重试不该刷出假历史）。"""
        self._seed()
        c1 = runcontext.build(self.conn, self.cfg, "run-1", "2026-12-08", ["bond"])
        c2 = runcontext.build(self.conn, self.cfg, "run-1", "2026-12-08", ["bond"])
        self.assertEqual(c1["context_id"], c2["context_id"])
        n = self.conn.execute("SELECT COUNT(*) FROM run_context_v2").fetchone()[0]
        self.assertEqual(n, 1)

    def test_scope_membership_frozen_per_context(self):
        """S4：后来补的净值不得改写历史快照的池成员。"""
        self._seed(3, nav_date="2026-12-04")
        self._fund("LATE")
        self._nav("LATE", "2026-12-04")
        self.conn.commit()
        c1 = runcontext.build(self.conn, self.cfg, "run-1", "2026-12-05", ["bond"])
        # 第二轮：LATE 补上 12-07 净值
        self._nav("LATE", "2026-12-07")
        for i in range(3):
            self._nav("F%02d" % i, "2026-12-07")
        self.conn.commit()
        c2 = runcontext.build(self.conn, self.cfg, "run-2", "2026-12-08", ["bond"])
        old = {r["fcode"]: dict(r) for r in self.conn.execute(
            "SELECT fcode, nav_on_date, last_nav_date FROM universe_scope_v2 WHERE context_id=?",
            (c1["context_id"],))}
        new = {r["fcode"]: dict(r) for r in self.conn.execute(
            "SELECT fcode, nav_on_date, last_nav_date FROM universe_scope_v2 WHERE context_id=?",
            (c2["context_id"],))}
        # 历史快照里 LATE 停在 12-04；新快照才看到 12-07。旧行不被 UPDATE。
        self.assertEqual(old["LATE"]["last_nav_date"], "2026-12-04")
        self.assertEqual(new["LATE"]["last_nav_date"], "2026-12-07")

    def test_link_is_exclusive_and_visible_from_screen_run(self):
        """S6：一个 context 只能绑一个 screen_run；绑定后 screen_run.context_id 可反查。"""
        self._seed()
        ctx = runcontext.build(self.conn, self.cfg, "daily-1", "2026-12-08", ["bond"])
        self._screen("screen-A", "2026-12-08", "2026-12-07")
        self._screen("screen-B", "2026-12-08", "2026-12-07")
        self.conn.commit()
        runcontext.link_context(self.conn, ctx["context_id"], "screen-A")
        with self.assertRaises(runcontext.ContextError):
            runcontext.link_context(self.conn, ctx["context_id"], "screen-B")
        row = self.conn.execute("SELECT context_id FROM screen_run WHERE run_id='screen-A'"
                                ).fetchone()
        self.assertEqual(row["context_id"], ctx["context_id"])
        other = self.conn.execute("SELECT context_id FROM screen_run WHERE run_id='screen-B'"
                                  ).fetchone()
        self.assertIsNone(other["context_id"])
        self.assertEqual(runcontext.load_by_run(self.conn, "screen-A")["context_id"],
                         ctx["context_id"])

    def test_published_context_survives_failed_later_run(self):
        """S3/S7：失败轮更晚，也不能成为"当前口径"。"""
        self._seed()
        good = runcontext.build(self.conn, self.cfg, "run-good", "2026-12-08", ["bond"])
        self._screen("screen-good", "2026-12-08", "2026-12-07")
        runcontext.link_context(self.conn, good["context_id"], "screen-good")
        self._publish("pub-1", "screen-good", 94, good["context_id"])
        runcontext.mark_status(self.conn, good["context_id"], "published", completed=True)
        self.conn.commit()
        bad = runcontext.build(self.conn, self.cfg, "run-bad", "2026-12-08", ["bond"])
        runcontext.mark_status(self.conn, bad["context_id"], "failed", completed=True)
        self.conn.commit()
        latest = runcontext.latest_published(self.conn)
        self.assertEqual(latest["context_id"], good["context_id"])
        # latest() 会看到失败轮——这正是"健康页必须用 latest_published"的理由
        self.assertEqual(runcontext.latest(self.conn)["context_id"], bad["context_id"])

    def test_terminal_status_cannot_be_rewritten(self):
        """已发布/失败/废弃是终态：再改就是伪造历史。"""
        self._seed()
        ctx = runcontext.build(self.conn, self.cfg, "run-1", "2026-12-08", ["bond"])
        runcontext.mark_status(self.conn, ctx["context_id"], "published", completed=True)
        for status in ("failed", "abandoned", "built"):
            with self.assertRaises(runcontext.ContextError):
                runcontext.mark_status(self.conn, ctx["context_id"], status)
        row = self.conn.execute("SELECT status FROM run_context_v2 WHERE context_id=?",
                                (ctx["context_id"],)).fetchone()
        self.assertEqual(row["status"], "published")

    def test_metric_as_of_written_once(self):
        self._seed()
        ctx = runcontext.build(self.conn, self.cfg, "run-1", "2026-12-08", ["bond"])
        runcontext.set_metric_as_of(self.conn, ctx["context_id"], "2026-12-07")
        runcontext.set_metric_as_of(self.conn, ctx["context_id"], "2026-12-07")  # 同值 no-op
        with self.assertRaises(runcontext.ContextError):
            runcontext.set_metric_as_of(self.conn, ctx["context_id"], "2026-12-04")


class EffectiveDateTest(SnapshotBase):
    def test_no_nav_never_falls_back_to_business_date(self):
        """S8：没有有效净值日就是 None，不能拿任务日顶上。"""
        self._fund("A")
        self.conn.commit()
        ctx = runcontext.build(self.conn, self.cfg, "run-1", "2026-12-08", ["bond"])
        self.assertIsNone(ctx["nav_as_of"])
        row = self.conn.execute("SELECT nav_as_of FROM run_context_v2 WHERE context_id=?",
                                (ctx["context_id"],)).fetchone()
        self.assertIsNone(row["nav_as_of"])

    def test_effective_date_comes_from_should_disclose_pool(self):
        self._seed(10)
        self._fund("DEAD", fund_status="liquidated")
        self._nav("DEAD", "2026-12-07")
        self.conn.commit()
        ctx = runcontext.build(self.conn, self.cfg, "run-1", "2026-12-07", ["bond"])
        self.assertEqual(ctx["nav_as_of"], "2026-12-07")
        self.assertEqual(ctx["coverage_pct"], 100.0)
        self.assertEqual(ctx["universe_size"], 10)
        self.assertEqual(ctx["screening_size"], 10)
        self.assertEqual(ctx["monitor_size"], 11)


if __name__ == "__main__":
    unittest.main()
