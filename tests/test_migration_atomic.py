# -*- coding: utf-8 -*-
"""迁移原子性（m08764 §三.9「失败恢复」）。

旧实现用 `conn.executescript(sql)`：它先隐式 COMMIT 已有事务，脚本内每条语句
各自自动提交 —— 迁移中途失败会留下半套 schema，且 `schema_migration` 没有记录，
重跑直接撞 "duplicate column name"。这里锁住新语义：整份迁移一个事务，失败全回滚。
"""
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fundana import db


class MigrationAtomicTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mig_"))
        self.mig = self.tmp / "migrations"
        self.mig.mkdir()
        self.conn = sqlite3.connect(str(self.tmp / "t.db"))
        self.conn.row_factory = sqlite3.Row

    def tearDown(self):
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self):
        with mock.patch.object(db, "MIGRATIONS", self.mig):
            return db.migrate(self.conn)

    def test_applies_then_idempotent(self):
        (self.mig / "0001_a.sql").write_text(
            "CREATE TABLE t(x INTEGER);\nINSERT INTO t(x) VALUES(1);\n", encoding="utf-8")
        self.assertEqual(self._run(), ["0001_a.sql"])
        self.assertEqual(self._run(), [])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM t").fetchone()[0], 1)

    def test_failed_migration_rolls_back_whole_file(self):
        (self.mig / "0001_bad.sql").write_text(
            "CREATE TABLE t(x INTEGER);\n"
            "ALTER TABLE t ADD COLUMN y TEXT;\n"
            "ALTER TABLE t ADD COLUMN y TEXT;\n", encoding="utf-8")
        with self.assertRaises(sqlite3.OperationalError):
            self._run()
        # 整份回滚：表不存在，也没有半套列，schema_migration 不留记录
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='t'").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM schema_migration").fetchone()[0], 0)

    def test_rerun_after_failure_can_succeed(self):
        bad = self.mig / "0001_x.sql"
        bad.write_text("CREATE TABLE t(x INTEGER);\nALTER TABLE t ADD COLUMN y TEXT;\n"
                       "ALTER TABLE t ADD COLUMN y TEXT;\n", encoding="utf-8")
        with self.assertRaises(sqlite3.OperationalError):
            self._run()
        bad.write_text("CREATE TABLE t(x INTEGER);\nALTER TABLE t ADD COLUMN y TEXT;\n",
                       encoding="utf-8")
        self.assertEqual(self._run(), ["0001_x.sql"])
        cols = [r["name"] for r in self.conn.execute("PRAGMA table_info(t)")]
        self.assertEqual(cols, ["x", "y"])

    def test_semicolon_inside_string_literal_is_not_a_split_point(self):
        (self.mig / "0001_s.sql").write_text(
            "CREATE TABLE t(x TEXT);\nINSERT INTO t(x) VALUES('a;b');\n", encoding="utf-8")
        self._run()
        self.assertEqual(self.conn.execute("SELECT x FROM t").fetchone()[0], "a;b")

    def test_migrate_inside_caller_transaction_does_not_nest(self):
        """调用方已在事务里时不能 BEGIN（会抛 transaction within transaction）。"""
        (self.mig / "0001_t.sql").write_text("CREATE TABLE t(x INTEGER);\n", encoding="utf-8")
        self.conn.execute("CREATE TABLE IF NOT EXISTS schema_migration"
                          "(version TEXT PRIMARY KEY, applied_at TEXT NOT NULL, sha256 TEXT NOT NULL)")
        self.conn.execute("INSERT INTO schema_migration(version, applied_at, sha256) VALUES('0000_x','now','x')")
        self.assertTrue(self.conn.in_transaction)
        self.assertEqual(self._run(), ["0001_t.sql"])   # 不抛错
        self.conn.commit()
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='t'").fetchone()[0], 1)

    def test_comment_only_file_is_recorded_without_statements(self):
        (self.mig / "0001_c.sql").write_text("-- 只有注释\n-- 没有语句\n", encoding="utf-8")
        self.assertEqual(self._run(), ["0001_c.sql"])

    def test_split_statements_keeps_multi_statement_order(self):
        stmts = db.split_statements(
            "CREATE TABLE a(x);\n-- c\nINSERT INTO a VALUES(1);\nINSERT INTO a VALUES(2);\n")
        self.assertEqual(len(stmts), 3)
        self.assertTrue(stmts[0].startswith("CREATE TABLE a"))
        self.assertTrue(stmts[2].startswith("INSERT INTO a VALUES(2)"))


if __name__ == "__main__":
    unittest.main()
