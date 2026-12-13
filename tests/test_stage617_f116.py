# -*- coding: utf-8 -*-
"""F-116：/api/v1/publications/current 的 manifest 缺日期字段。

validated.json 是发布产物清单，本来就没有 nav_as_of / metric_as_of；
前端 hero 直接读这两个键，于是"指标日（发布冻结）"永远显示"未提供"，
而库里 publication 行明明有 2026-12-11。这里锁住补齐逻辑：
只补缺失，不覆盖 manifest 自己的值。
"""
from __future__ import annotations

import sqlite3
import unittest

from fundana.api.server import _merge_publication_dates, _publication_row


def _row(nav="2026-12-11", metric="2026-12-11", cov="2026-12-11", pct=95.7559):
    return sqlite3.Row.__new__(sqlite3.Row) if False else {
        "nav_as_of": nav, "metric_as_of": metric,
        "coverage_as_of": cov, "coverage_pct": pct,
    }


class MergePublicationDatesTest(unittest.TestCase):
    def test_fills_missing_dates_from_row(self):
        manifest = {"publication_id": "p1", "generation": 102}
        out = _merge_publication_dates(manifest, _row())
        self.assertEqual(out["nav_as_of"], "2026-12-11")
        self.assertEqual(out["metric_as_of"], "2026-12-11")
        self.assertEqual(out["coverage_as_of"], "2026-12-11")
        self.assertAlmostEqual(out["coverage_pct"], 95.7559)

    def test_does_not_overwrite_manifest_values(self):
        manifest = {"nav_as_of": "2026-12-10", "metric_as_of": "2026-12-10"}
        out = _merge_publication_dates(manifest, _row())
        self.assertEqual(out["nav_as_of"], "2026-12-10")
        self.assertEqual(out["metric_as_of"], "2026-12-10")
        self.assertEqual(out["coverage_as_of"], "2026-12-11")

    def test_no_row_keeps_manifest_untouched(self):
        manifest = {"publication_id": "p1"}
        out = _merge_publication_dates(manifest, None)
        self.assertNotIn("nav_as_of", out)

    def test_row_lookup_returns_none_on_broken_schema(self):
        conn = sqlite3.connect(":memory:")
        try:
            self.assertIsNone(_publication_row(conn, {"publication_id": "p1"}))
        finally:
            conn.close()

    def test_row_lookup_prefers_latest_generation(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE publication (publication_id TEXT, run_id TEXT, generation INT,"
            " nav_as_of TEXT, metric_as_of TEXT, coverage_as_of TEXT, coverage_pct REAL)")
        conn.executemany(
            "INSERT INTO publication VALUES (?,?,?,?,?,?,?)",
            [("old", "r1", 101, "2026-12-10", "2026-12-10", "2026-12-10", 94.85),
             ("new", "r2", 102, "2026-12-11", "2026-12-11", "2026-12-11", 95.7559)])
        row = _publication_row(conn, {"publication_id": "new", "run_id": "r2"})
        self.assertEqual(row["nav_as_of"], "2026-12-11")
        conn.close()


if __name__ == "__main__":
    unittest.main()
