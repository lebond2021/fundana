"""Stage 6.14 §6：迁移风险评级只看会执行的语句，不看注释与列名。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fundana import guards


class StripCommentsTest(unittest.TestCase):
    def test_line_and_block_comments_removed(self):
        sql = "SELECT 1; -- UPDATE publication\n/* DELETE FROM x */ SELECT 2;"
        out = guards._strip_sql_comments(sql)
        self.assertNotIn("UPDATE", out)
        self.assertNotIn("DELETE", out)
        self.assertIn("SELECT 1;", out)
        self.assertIn("SELECT 2;", out)

    def test_quoted_string_kept(self):
        sql = "INSERT INTO t VALUES ('-- not a comment');"
        out = guards._strip_sql_comments(sql)
        self.assertIn("'-- not a comment'", out)


class IdentifierMatchTest(unittest.TestCase):
    def test_column_name_does_not_match_table(self):
        self.assertFalse(guards._mentions_identifier(
            "CREATE TABLE T(PUBLICATION_ID TEXT)", "publication"))
        self.assertTrue(guards._mentions_identifier(
            "ALTER TABLE PUBLICATION ADD X", "publication"))


class ClassifyPendingTest(unittest.TestCase):
    def _classify(self, sql: str):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "0099_test.sql").write_text(sql, encoding="utf-8")
            return guards.classify_pending(["0099_test.sql"], migrations_dir=Path(tmp))

    def test_comment_only_mention_is_not_high_risk(self):
        info = self._classify(
            "-- 这次迁移会在 publication / schema_migration 上加东西\n"
            "CREATE TABLE IF NOT EXISTS forward_observation_revision(\n"
            "  publication_id TEXT, reason TEXT);\n")
        self.assertEqual(info["risk"], "low")
        self.assertEqual(info["items"][0]["critical_tables"], [])

    def test_additive_change_on_critical_table_is_high(self):
        info = self._classify("ALTER TABLE fund_nav_daily ADD COLUMN x REAL;")
        self.assertEqual(info["risk"], "high")
        self.assertEqual(info["items"][0]["critical_tables"], ["fund_nav_daily"])

    def test_mutating_critical_table_is_critical(self):
        info = self._classify("DELETE FROM publication;")
        self.assertEqual(info["risk"], "critical")

    def test_real_0065_is_low(self):
        info = guards.classify_pending(["0065_forward_revision.sql"])
        self.assertEqual(info["risk"], "low")


if __name__ == "__main__":
    unittest.main()
