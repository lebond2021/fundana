"""启动期迁移：新代码 + 旧数据卷不能在第一个请求上 500。

2026-11-20 现场：镜像重建后 api 仍是旧库（0040），/api/v1/health/daily 直接报
no such column: abandon_reason。serve() 现在启动时先 db.ensure_schema()。
"""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fundana import db
from fundana.api import server as server_mod


class _Cfg:
    def __init__(self, root: Path):
        self.root = root
        self.db_path = root / "var" / "db" / "test.db"
        self.app = {"db": {"busy_timeout_ms": 5000, "wal": False}}


class TestEnsureSchema(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = _Cfg(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_applies_all_migrations_then_noop(self):
        applied = db.ensure_schema(self.cfg)
        self.assertIn("0041_watchdog_gap.sql", applied)
        self.assertEqual(db.ensure_schema(self.cfg), [])

    def test_watchdog_columns_and_gap_queue_exist(self):
        db.ensure_schema(self.cfg)
        conn = sqlite3.connect(self.cfg.db_path)
        try:
            cols = {row[1] for row in conn.execute("PRAGMA table_info(run)")}
            self.assertIn("heartbeat_at", cols)
            self.assertIn("abandon_reason", cols)
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("nav_gap_queue", tables)
        finally:
            conn.close()

    def test_serve_calls_ensure_schema_before_serving(self):
        # 回归护栏：serve() 里删掉这行，旧库 + 新代码又会变回 500
        src = Path(server_mod.__file__).read_text(encoding="utf-8")
        head = src.split("def serve(", 1)[1]
        self.assertIn("db.ensure_schema(cfg)", head.split("def ", 1)[0])


if __name__ == "__main__":
    unittest.main()
