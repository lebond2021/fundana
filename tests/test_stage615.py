"""Stage 6.15 §6 P0：基金详情债券持仓必须绑定单一报告期。

真实缺陷（1.0.24/1.0.26 生产）：472007 详情页环图中心显示 **2021.95%**，
分类为利率债 1391.46%（129 只）/ 其他债券 380.71%（57 只）/ 可转债 249.78%（99 只）。
根因不是图表配色，而是 fundana/api/server.py 的两条查询都没有 report_period 过滤：

    SELECT ... FROM fund_holding_bond WHERE fcode=? ORDER BY pct_nav DESC LIMIT 15
    SELECT bond_class, COUNT(*), SUM(pct_nav) ... WHERE fcode=? GROUP BY 1

该基金库内有 43 个季度（2016Q1–2026Q3），逐季合计 39.20/50.28/.../44.75%，
全周期相加就得到 2021.95%。后果有两个，都会误导投资判断：

1. 环图把 10 年前的券按"占净值"展示，读者会以为当前持仓 20 倍净值；
2. 明细表 15 行按 pct_nav 排序跨期混合，最新季的券反而排不上。

本文件锁定三条口径：
* 只取一个报告期（优先"已到法定披露日"的最新季，与 risk_gate 同判据）；
* 合计 >100 如实标注 over_nav，不截断、不归一化成 100%；
* 报告当前季与"发布冻结净值日对应的报告期"是否一致（in_published_metrics）。
"""
from __future__ import annotations

import sqlite3
import unittest
from unittest import mock

from fundana.api import server

H, M = "fund_holding_bond", "publication"


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        f"""
        CREATE TABLE {H} (fcode TEXT, report_period TEXT, bond_code TEXT, bond_name TEXT,
            pct_nav REAL, market_value_wan REAL, bond_class TEXT, raw_sha256 TEXT);
        CREATE TABLE {M} (publication_id TEXT PRIMARY KEY, generation INTEGER, created_at TEXT,
            nav_as_of TEXT, metric_as_of TEXT, status TEXT);
        """
    )
    return conn


def _hold(fcode, period, code, name, pct, cls="rate"):
    return (fcode, period, code, name, pct, 1000.0, cls, None)


def _holder():
    """_holdings_block 只用 conn/fcode，不碰 self 状态；直接借 Handler 的方法即可。"""
    return server.Handler.__new__(server.Handler)


def _pub(conn, nav_as_of, status="committed"):
    conn.execute(f"INSERT INTO {M} VALUES ('p1',1,'2026-12-11T00:00:00',?,?,'committed')"
                 if status == "committed" else
                 f"INSERT INTO {M} VALUES ('p1',1,'2026-12-11T00:00:00',?,?,?)",
                 (nav_as_of, nav_as_of))


class SinglePeriodTest(unittest.TestCase):
    """2021.95% 的直接反例：跨 4 个季度合计 2021.95，单季合计只有 44.75。"""

    def setUp(self):
        self.conn = _conn()
        # 2024Q4 合计 1900（历史长尾：像 472007 的 2016–2020 高杠杆季）
        self.conn.execute(f"INSERT INTO {H} VALUES (?,?,?,?,?,?,?,?)",
                          _hold("472007", "2024Q4", "180205", "18国开05", 1200.0))
        self.conn.execute(f"INSERT INTO {H} VALUES (?,?,?,?,?,?,?,?)",
                          _hold("472007", "2024Q4", "113044", "大秦转债", 700.0, "convertible"))
        # 2025Q2 合计 44.75（最新已披露季，真实量级）
        for code, name, pct, cls in (("200203", "20国开03", 30.0, "rate"),
                                     ("019688", "22国债23", 10.0, "rate"),
                                     ("128125", "华阳转债", 4.75, "convertible")):
            self.conn.execute(f"INSERT INTO {H} VALUES (?,?,?,?,?,?,?,?)",
                              _hold("472007", "2025Q2", code, name, pct, cls))
        _pub(self.conn, "2025-09-30")

    def test_holdings_only_latest_period(self):
        rows, summary, meta = _holder()._holdings_block(self.conn, "472007")
        self.assertEqual(meta["report_period"], "2025Q2")
        self.assertEqual({r["report_period"] for r in rows}, {"2025Q2"})
        self.assertEqual(len(rows), 3)
        self.assertEqual(meta["rows_in_period"], 3)
        # 环图中心值必须等于单季合计，不能是 1244.75（跨期相加）
        self.assertAlmostEqual(meta["weight_sum_pct"], 44.75, places=6)
        total = sum(s["pct_nav"] for s in summary)
        self.assertAlmostEqual(total, 44.75, places=6)
        self.assertFalse(meta["over_nav"])

    def test_summary_counts_single_period(self):
        _, summary, _ = _holder()._holdings_block(self.conn, "472007")
        by = {s["bond_class"]: s for s in summary}
        self.assertEqual(by["rate"]["count"], 2)
        self.assertEqual(by["convertible"]["count"], 1)
        self.assertAlmostEqual(by["rate"]["pct_nav"], 40.0)
        # 1244.75 是 bug 值，必须不出现
        self.assertNotIn("other", by)

    def test_periods_available_and_deadline(self):
        _, _, meta = _holder()._holdings_block(self.conn, "472007")
        self.assertEqual(meta["periods_available"], 2)
        self.assertEqual(meta["period_end"], "2025-06-30")
        # 2025Q2 期末=6-30 → 半年报口径 60 天（季报 21 天），上限 8-29
        self.assertEqual(meta["disclosure_deadline"], "2025-08-29")
        self.assertTrue(meta["disclosed"])

    def test_in_published_metrics_flag(self):
        _, _, meta = _holder()._holdings_block(self.conn, "472007")
        # 发布净值日 2025-09-30：2025Q2 已披露 → 一致
        self.assertTrue(meta["in_published_metrics"])
        self.assertEqual(meta["published_report_period"], "2025Q2")

    def test_in_published_metrics_false_when_newer_period(self):
        self.conn.execute(f"DELETE FROM {M}")
        _pub(self.conn, "2025-06-01")  # 2025Q2 尚未到披露日（半年报 60 天）
        _, _, meta = _holder()._holdings_block(self.conn, "472007")
        self.assertEqual(meta["report_period"], "2025Q2")
        self.assertEqual(meta["published_report_period"], "2024Q4")
        self.assertFalse(meta["in_published_metrics"])


class OverNavTest(unittest.TestCase):
    """合计 >100 是杠杆/回购或口径差异，必须如实标出，不能截断成 100。"""

    def test_over_nav_flagged(self):
        conn = _conn()
        for code, pct in (("180205", 90.53), ("170215", 46.0), ("210204", 24.25)):
            conn.execute(f"INSERT INTO {H} VALUES (?,?,?,?,?,?,?,?)",
                         _hold("010983", "2025Q2", code, code, pct))
        _pub(conn, "2025-09-30")
        _, _, meta = _holder()._holdings_block(conn, "010983")
        self.assertAlmostEqual(meta["weight_sum_pct"], 160.78, places=6)
        self.assertTrue(meta["over_nav"])

    def test_under_nav_not_flagged(self):
        conn = _conn()
        conn.execute(f"INSERT INTO {H} VALUES (?,?,?,?,?,?,?,?)",
                     _hold("000001", "2025Q2", "019688", "22国债23", 60.0))
        _pub(conn, "2025-09-30")
        _, _, meta = _holder()._holdings_block(conn, "000001")
        self.assertFalse(meta["over_nav"])


class UndisclosedPeriodTest(unittest.TestCase):
    """最新季还没到法定披露日：可以用库内最新季展示，但必须 disclosed=false。"""

    def test_falls_back_to_latest_and_marks_undisclosed(self):
        conn = _conn()
        conn.execute(f"INSERT INTO {H} VALUES (?,?,?,?,?,?,?,?)",
                     _hold("999999", "2026Q3", "019688", "22国债23", 30.0))
        with mock.patch("fundana.db.today_cn", return_value="2026-10-01"):
            _, _, meta = _holder()._holdings_block(conn, "999999")
        self.assertEqual(meta["report_period"], "2026Q3")
        self.assertFalse(meta["disclosed"])
        self.assertEqual(meta["disclosure_deadline"], "2026-10-21")
        self.assertTrue(meta["over_nav"] is not None)


class EmptyAndLimitTest(unittest.TestCase):
    def test_no_holdings(self):
        conn = _conn()
        rows, summary, meta = _holder()._holdings_block(conn, "000000")
        self.assertEqual((rows, summary), ([], []))
        self.assertIsNone(meta["report_period"])
        self.assertEqual(meta["periods_available"], 0)

    def test_limit_15_and_sorted(self):
        conn = _conn()
        for i in range(20):
            conn.execute(f"INSERT INTO {H} VALUES (?,?,?,?,?,?,?,?)",
                         _hold("123456", "2025Q2", f"c{i:02d}", f"债{i}", float(i)))
        _pub(conn, "2025-09-30")
        rows, _, meta = _holder()._holdings_block(conn, "123456")
        self.assertEqual(len(rows), 15)
        self.assertEqual(meta["rows_in_period"], 20)
        self.assertEqual([r["pct_nav"] for r in rows][:3], [19.0, 18.0, 17.0])


class SourceContractTest(unittest.TestCase):
    """守住根因：详情端点不得再用无 report_period 过滤的持仓聚合。"""

    def test_no_periodless_holding_aggregate(self):
        from pathlib import Path
        src = Path(server.__file__).read_text(encoding="utf-8")
        # 全文件口径：跨期聚合必须消失，_fund 必须走单期助手
        self.assertNotIn("FROM fund_holding_bond WHERE fcode=? GROUP BY 1", src)
        self.assertNotIn("FROM fund_holding_bond WHERE fcode=? ORDER BY pct_nav DESC", src)
        self.assertIn("self._holdings_block(conn, fcode)", src)
        # 助手自身必须带 report_period 过滤（两条查询各一处）
        helper = src[src.index("def _holdings_block("):src.index("def _fund(")]
        self.assertGreaterEqual(helper.count("AND report_period=?"), 3)


if __name__ == "__main__":
    unittest.main()
