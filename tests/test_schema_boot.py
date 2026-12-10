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

    def test_serve_prepares_schema_before_serving(self):
        """回归护栏：serve() 必须先走 prepare_schema。

        2026-11-20 的 500 要求启动即迁移；2026-12-10 16:19 事故（备份命令漏了
        --entrypoint，入口直接起 serve，0056–0058 在无备份、维护窗外被应用）
        要求迁移必须显式。两件事的平衡点是 prepare_schema：迁移清单为空就
        放行，非空且没有 FUNDANA_AUTO_MIGRATE 就以退出码 3 拒绝启动。
        """
        src = Path(server_mod.__file__).read_text(encoding="utf-8")
        head = src.split("def serve(", 1)[1].split("def ", 1)[0]
        self.assertIn("prepare_schema(cfg)", head)
        self.assertNotIn("db.ensure_schema(cfg)", head)
        prep = src.split("def prepare_schema(", 1)[1].split("\ndef ", 1)[0]
        self.assertIn("pending_migrations", prep)
        self.assertIn("FUNDANA_AUTO_MIGRATE", prep)
        self.assertIn("SystemExit(3)", prep)


if __name__ == "__main__":
    unittest.main()
