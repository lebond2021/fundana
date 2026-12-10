"""A5 / F-11：daily 跨进程互斥。

覆盖 scheduler / compose run / CLI 手动 / 人工补跑四个入口共用一把 DB 锁：
并发、崩溃残留、僵尸接管、状态查询、异常释放。
"""
from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path

from fundana import daily, db, lock as lock_mod


class StubCfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"
        self.sources = []

    def get(self, *keys, default=None):
        return default


class DailyLockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)
        self._orig_inner = daily._run_inner

    def tearDown(self):
        daily._run_inner = self._orig_inner
        self.conn.close()
        self.tmp.cleanup()

    def _fake_inner(self, result=None, gate=None, entered=None):
        def inner(cfg, conn, **kw):
            if entered is not None:
                entered.set()
            if gate is not None:
                gate.wait(15)
            return result or {"status": "success", "stages": []}
        return inner

    def _run_rows(self):
        return self.conn.execute("SELECT COUNT(*) FROM run").fetchone()[0]

    def test_concurrent_entry_is_locked_out(self):
        """两个入口同时跑：后到的直接 locked_out，不建 run、不动数据。"""
        entered, gate = threading.Event(), threading.Event()
        daily._run_inner = self._fake_inner(gate=gate, entered=entered)
        out = {}

        def worker():
            conn = db.connect(self.cfg)
            try:
                out["a"] = daily.run(self.cfg, conn, verbose=False)
            finally:
                conn.close()

        t = threading.Thread(target=worker)
        t.start()
        self.assertTrue(entered.wait(15))
        before = self._run_rows()
        second = daily.run(self.cfg, self.conn, verbose=False)
        self.assertEqual(second["status"], "locked_out")
        self.assertEqual(second["reason"], "lock_held")
        self.assertTrue(second["holder"].get("owner"))
        self.assertEqual(second["stages"], [])
        self.assertEqual(self._run_rows(), before)   # 没建 run
        gate.set()
        t.join(20)
        self.assertEqual(out["a"]["status"], "success")

    def test_lock_released_allows_next_run(self):
        daily._run_inner = self._fake_inner()
        first = daily.run(self.cfg, self.conn, verbose=False)
        self.assertEqual(first["status"], "success")
        row = lock_mod.holder(self.conn, lock_mod.DAILY_LOCK)
        self.assertTrue(row["released_at"])
        second = daily.run(self.cfg, self.conn, verbose=False)
        self.assertEqual(second["status"], "success")

    def test_exception_still_releases_lock(self):
        def boom(cfg, conn, **kw):
            raise RuntimeError("boom")
        daily._run_inner = boom
        with self.assertRaises(RuntimeError):
            daily.run(self.cfg, self.conn, verbose=False)
        self.assertFalse(lock_mod.is_held(self.conn, lock_mod.DAILY_LOCK))

    def test_crashed_holder_is_stolen(self):
        """进程被 OOM/重启打断：心跳过期才允许接管。"""
        self.conn.execute(
            "INSERT INTO daily_lock(lock_name, owner, run_id, host, pid, acquired_at,"
            " heartbeat_at, ttl_seconds, released_at) VALUES(?,?,?,?,?,?,?,?,NULL)",
            (lock_mod.DAILY_LOCK, "deadhost:999:dead", "run-dead", "deadhost", 999,
             "2026-12-08T00:00:00+08:00", "2026-12-08T00:00:00+08:00", 60))
        self.conn.commit()
        self.assertFalse(lock_mod.is_held(self.conn, lock_mod.DAILY_LOCK))
        daily._run_inner = self._fake_inner()
        out = daily.run(self.cfg, self.conn, verbose=False)
        self.assertEqual(out["status"], "success")
        events = [r["action"] for r in self.conn.execute(
            "SELECT action FROM daily_lock_event WHERE lock_name=? ORDER BY id",
            (lock_mod.DAILY_LOCK,))]
        self.assertIn("stolen", events)

    def test_live_holder_from_other_host_blocks(self):
        """容器内外、不同进程看的是同一把锁：别人的新鲜心跳就是不能抢。"""
        self.conn.execute(
            "INSERT INTO daily_lock(lock_name, owner, run_id, host, pid, acquired_at,"
            " heartbeat_at, ttl_seconds, released_at) VALUES(?,?,?,?,?,?,?,?,NULL)",
            (lock_mod.DAILY_LOCK, "otherhost:42:abc", "run-other", "otherhost", 42,
             db.now_iso(), db.now_iso(), 1800))
        self.conn.commit()
        called = []
        daily._run_inner = lambda cfg, conn, **kw: called.append(1) or {"status": "success"}
        out = daily.run(self.cfg, self.conn, verbose=False)
        self.assertEqual(out["status"], "locked_out")
        self.assertEqual(called, [])

    def test_long_running_task_is_not_reclaimed(self):
        """心跳还在的长任务不能被当成僵尸抢走。"""
        owner = lock_mod.acquire(self.conn, lock_mod.DAILY_LOCK, ttl=60, owner="me:1:x")
        lock_mod.set_run_id(self.conn, lock_mod.DAILY_LOCK, "run-live")
        self.assertTrue(lock_mod.heartbeat(self.conn, lock_mod.DAILY_LOCK, owner))
        self.assertTrue(lock_mod.is_held(self.conn, lock_mod.DAILY_LOCK))
        st = lock_mod.status(self.conn, lock_mod.DAILY_LOCK)
        self.assertTrue(st["held"])
        self.assertEqual(st["holder"]["run_id"], "run-live")
        with self.assertRaises(lock_mod.LockHeld):
            lock_mod.acquire(self.conn, lock_mod.DAILY_LOCK, ttl=60, owner="thief:2:y")
        self.assertTrue(lock_mod.release(self.conn, lock_mod.DAILY_LOCK, owner))

    def test_source_is_passed_through(self):
        """§七.6：调度来源要能传到 _run_inner（并最终写进 run.notes）。"""
        seen = {}

        def inner(cfg, conn, **kw):
            seen.update(kw)
            return {"status": "success", "stages": []}

        daily._run_inner = inner
        daily.run(self.cfg, self.conn, verbose=False, source="auto")
        self.assertEqual(seen.get("source"), "auto")


if __name__ == "__main__":
    unittest.main()
