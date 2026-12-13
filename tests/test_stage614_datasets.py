"""F-92：/meta/datasets 的覆盖证据行必须引用已发布那一代，且不合格证据不得显示成 frozen。"""
from __future__ import annotations

import json
import sqlite3
import unittest

from fundana import datasets


def _conn(rows):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE publication (publication_id TEXT PRIMARY KEY, generation INT,"
                 " created_at TEXT, nav_as_of TEXT, metric_as_of TEXT, status TEXT,"
                 " coverage_as_of TEXT, coverage_pct REAL, coverage_qualified INT,"
                 " coverage_basis TEXT, context_id TEXT, coverage_evidence_id TEXT)")
    conn.execute("CREATE TABLE run_context_v2 (context_id TEXT PRIMARY KEY, created_at TEXT,"
                 " business_date TEXT, completed_at TEXT, universe_size INT, coverage_pct REAL,"
                 " universe_hash TEXT, coverage_as_of TEXT, coverage_evidence_json TEXT,"
                 " coverage_evidence_id TEXT)")
    for ctx, created, cov_as_of, ev, ev_id in rows:
        conn.execute("INSERT INTO run_context_v2 (context_id, created_at, business_date,"
                     " completed_at, universe_size, coverage_pct, universe_hash,"
                     " coverage_as_of, coverage_evidence_json, coverage_evidence_id)"
                     " VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (ctx, created, "2026-12-11", created, 8742, 88.88, "uh", cov_as_of, ev, ev_id))
    conn.execute("INSERT INTO publication VALUES ('p1',100,'2026-12-11T07:38:46+08:00',"
                 "'2026-12-10','2026-12-10','committed','2026-12-10',88.88,0,'legacy',?,?)",
                 (rows[0][0], None))
    conn.commit()
    return conn


def _cov(conn):
    inv = datasets.inventory(conn, business_date="2026-12-11")
    return [d for d in inv["datasets"] if d["dataset"] == "coverage"][0]


class CoverageDatasetSourceTest(unittest.TestCase):
    def test_uses_published_context_not_latest(self):
        # 最新上下文是 12-11 被拦下的那轮（有证据），已发布那代没有证据
        rows = [("ctx-pub", "2026-12-11T07:00:00+08:00", None, None, None),
                ("ctx-latest", "2026-12-11T21:33:17+08:00", "2026-12-11",
                 json.dumps({"status": "unqualified", "blocked_by": ["due_coverage_below_97"]}), "ev1")]
        cov = _cov(_conn(rows))
        self.assertEqual(cov["status"], "unverified")
        self.assertIsNone(cov["as_of"])
        self.assertIn("coverage_evidence_json 为 NULL", cov["status_reason"])

    def test_unqualified_evidence_is_not_frozen(self):
        ev = {"status": "unqualified", "blocked_by": ["due_coverage_below_97"],
              "computed_at": "2026-12-11T21:33:17+08:00"}
        rows = [("ctx-pub", "2026-12-11T21:33:17+08:00", "2026-12-11",
                 json.dumps(ev), "ev1")]
        cov = _cov(_conn(rows))
        self.assertEqual(cov["status"], "unqualified")
        self.assertEqual(cov["evidence_status"], "unqualified")
        self.assertEqual(cov["blocked_by"], ["due_coverage_below_97"])
        self.assertIn("不合格", cov["note"])

    def test_qualified_evidence_is_frozen(self):
        ev = {"status": "qualified", "blocked_by": [], "computed_at": "2026-12-11T07:00:00+08:00"}
        rows = [("ctx-pub", "2026-12-11T07:00:00+08:00", "2026-12-10", json.dumps(ev), "ev2")]
        cov = _cov(_conn(rows))
        self.assertEqual(cov["status"], "frozen")
        self.assertEqual(cov["as_of"], "2026-12-10")
        self.assertIsNone(cov["note"])


if __name__ == "__main__":
    unittest.main()
