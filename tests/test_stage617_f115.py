"""F-115：/meta/datasets 自己取 publication 时必须带 context_id，否则冻结池被判 unbound。

2026-12-13 17:46 生产实测：UI 概览一直显示"基金池与生命周期：没有可用的 as_of"，
池状态 unbound，而 publication 表里 context_id=0b52fa37… 明明存在、对应上下文
business_date=2026-12-11。根因是 inventory() 内部那条 SELECT 漏选 context_id /
coverage_evidence_id（F-92 加绑定后没同步这条查询）。
"""
from __future__ import annotations

import json
import sqlite3
import unittest

from fundana import datasets


def _conn(*, with_context=True):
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
    if with_context:
        conn.execute("INSERT INTO run_context_v2 VALUES (?,?,?,?,?,?,?,?,?,?)",
                     ("ctx-pub", "2026-12-12T22:50:00+08:00", "2026-12-11",
                      "2026-12-12T22:58:00+08:00", 8718, 95.7559, "uh",
                      "2026-12-11", None, "ev-1"))
    conn.execute("INSERT INTO publication VALUES ('p1',102,'2026-12-12T22:58:33+08:00',"
                 "'2026-12-11','2026-12-11','committed','2026-12-11',95.7559,1,"
                 "'active_pilot',?,?)", ("ctx-pub" if with_context else "ctx-missing", "ev-1"))
    conn.commit()
    return conn


def _pool(conn):
    inv = datasets.inventory(conn, business_date="2026-12-11")
    return [d for d in inv["datasets"] if d["dataset"] == "pool"][0], inv["warnings"]


class PoolBindingFromOwnQueryTest(unittest.TestCase):
    def test_pool_binds_to_publication_context(self):
        pool, warnings = _pool(_conn())
        self.assertEqual(pool["status"], "frozen")
        self.assertEqual(pool["as_of"], "2026-12-11")
        self.assertEqual(pool["frozen_value"], "2026-12-11")
        # 桩里没有净值表，nav/metric 的告警属预期；只断言池这一条不再出现
        self.assertFalse([w for w in warnings if "基金池与生命周期" in w])

    def test_missing_context_still_reports_unbound(self):
        pool, warnings = _pool(_conn(with_context=False))
        self.assertEqual(pool["status"], "unbound")
        self.assertIsNone(pool["as_of"])
        self.assertTrue([w for w in warnings if "基金池与生命周期" in w])
