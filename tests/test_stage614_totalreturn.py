"""Stage 6.14 §4：事件驱动总收益（totalreturn）单元测试。

守护四件事：
1. 除息日必须用 (nav_t × split + D) / nav_{t-1} − 1，而不是价格收益；
2. 拆分日必须按份额倍数还原，不能把净值腰斩当成 −50%；
3. 每笔收益都要带依据（event / daily_growth / accum_delta / price），可审计；
4. 未证实行（flat_unproven / unproven_no_reference）不得进入收益序列。
"""
from __future__ import annotations

import sqlite3
import unittest

from fundana.metrics import totalreturn as tr


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE fund_nav_daily(
        fcode TEXT, nav_date TEXT, unit_nav REAL, acc_nav REAL,
        growth_pct REAL, date_evidence TEXT,
        PRIMARY KEY(fcode, nav_date))""")
    conn.execute("""CREATE TABLE fund_corporate_action(
        event_id TEXT PRIMARY KEY, fcode TEXT, event_type TEXT, ex_date TEXT,
        cash_per_unit REAL, split_factor REAL)""")
    return conn


def _nav(conn, fcode, day, unit, acc=None, growth=None, evidence=None):
    conn.execute("INSERT INTO fund_nav_daily VALUES(?,?,?,?,?,?)",
                 (fcode, day, unit, acc, growth, evidence))


def _ev(conn, fcode, kind, day, cash=None, split=None):
    conn.execute("INSERT INTO fund_corporate_action VALUES(?,?,?,?,?,?)",
                 (fcode + kind + day, fcode, kind, day, cash, split))


class EventBasisTest(unittest.TestCase):
    def setUp(self):
        self.conn = _conn()

    def tearDown(self):
        self.conn.close()

    def test_dividend_day_uses_event_formula(self):
        # 单位净值 1.100 → 除息 0.05 → 1.060；价格收益 −3.64%，真实总收益 +0.91%
        _nav(self.conn, "A", "2026-12-08", 1.100, 1.100, 0.0)
        _nav(self.conn, "A", "2026-12-09", 1.060, 1.100, -3.6364)
        _ev(self.conn, "A", "dividend", "2026-12-09", cash=0.05)
        s = tr.build_returns(self.conn, "A", as_of="2026-12-10", mode="event")
        self.assertEqual(s.basis, [tr.BASIS_EVENT])
        # (1.060×1 + 0.05)/1.100 − 1 = +0.9091%，而价格口径是 −3.6364%
        self.assertAlmostEqual(s.returns[0], (1.060 + 0.05) / 1.100 - 1.0, places=12)
        self.assertEqual(s.events_applied, 1)
        self.assertEqual(s.events_orphan, 0)

    def test_price_mode_ignores_dividend(self):
        _nav(self.conn, "A", "2026-12-08", 1.100, 1.100, 0.0)
        _nav(self.conn, "A", "2026-12-09", 1.060, 1.100, -3.6364)
        _ev(self.conn, "A", "dividend", "2026-12-09", cash=0.05)
        s = tr.build_returns(self.conn, "A", as_of="2026-12-10", mode="price")
        self.assertAlmostEqual(s.returns[0], 1.060 / 1.100 - 1.0, places=12)
        self.assertEqual(s.basis, [tr.BASIS_PRICE])

    def test_split_day_is_rebased_not_halved(self):
        # 1 拆 2：净值 2.000 → 1.000，价格口径是 −50%，事件口径是 0%
        _nav(self.conn, "B", "2026-12-08", 2.000, 2.000, 0.0)
        _nav(self.conn, "B", "2026-12-09", 1.000, 2.000, -50.0)
        _ev(self.conn, "B", "split", "2026-12-09", split=2.0)
        s = tr.build_returns(self.conn, "B", as_of="2026-12-10", mode="event")
        self.assertAlmostEqual(s.returns[0], 0.0, places=12)
        self.assertEqual(s.basis, [tr.BASIS_EVENT])

    def test_growth_mode_prefers_vendor_growth(self):
        _nav(self.conn, "C", "2026-12-08", 1.000, 1.000, 0.0)
        _nav(self.conn, "C", "2026-12-09", 1.002, 1.002, 0.2)
        s = tr.build_returns(self.conn, "C", as_of="2026-12-10", mode="daily_growth")
        self.assertAlmostEqual(s.returns[0], 0.002, places=12)
        self.assertEqual(s.basis, [tr.BASIS_GROWTH])

    def test_accum_mode_falls_back_to_price_when_acc_missing(self):
        _nav(self.conn, "D", "2026-12-08", 1.000, None, None)
        _nav(self.conn, "D", "2026-12-09", 1.010, None, None)
        s = tr.build_returns(self.conn, "D", as_of="2026-12-10", mode="accum")
        self.assertEqual(s.basis, [tr.BASIS_PRICE])

    def test_unproven_rows_are_excluded(self):
        _nav(self.conn, "E", "2026-12-08", 1.000, 1.000, 0.0)
        _nav(self.conn, "E", "2026-12-09", 1.000, 1.000, 0.0, evidence="flat_unproven")
        _nav(self.conn, "E", "2026-12-10", 1.010, 1.010, 1.0)
        s = tr.build_returns(self.conn, "E", as_of="2026-12-11", mode="event")
        self.assertEqual(s.days, ["2026-12-10"])
        self.assertAlmostEqual(s.returns[0], 0.01, places=12)

    def test_orphan_event_is_counted_not_swallowed(self):
        # 事件落在最后一次观测之后（无任何区间覆盖它）：不能静默丢弃，必须计入 events_orphan
        _nav(self.conn, "F", "2026-12-08", 1.000, 1.000, 0.0)
        _nav(self.conn, "F", "2026-12-10", 1.000, 1.000, 0.0)
        _ev(self.conn, "F", "dividend", "2026-12-11", cash=0.02)
        s = tr.build_returns(self.conn, "F", as_of="2026-12-11", mode="event")
        self.assertEqual(s.events_seen, 1)
        self.assertEqual(s.events_applied, 0)
        self.assertEqual(s.events_orphan, 1)


class SummarizeTest(unittest.TestCase):
    def setUp(self):
        self.conn = _conn()

    def tearDown(self):
        self.conn.close()

    def test_summary_carries_basis_and_span(self):
        day = 1
        for i in range(0, 40):
            _nav(self.conn, "G", "2026-%02d-%02d" % (11 + (i // 28), 1 + (i % 28)),
                 1.0 + i * 0.0005, 1.0 + i * 0.0005, 0.05)
        s = tr.build_returns(self.conn, "G", as_of="2026-12-31", mode="event")
        out = tr.summarize(s, period_days=365)
        self.assertTrue(out["ok"])
        self.assertIn("daily_growth", out["basis"])
        self.assertGreater(out["span_days"], 0)
        self.assertIsNotNone(out["total_return_pct"])

    def test_shadow_metrics_covers_all_four_modes(self):
        _nav(self.conn, "H", "2026-12-08", 1.000, 1.000, 0.0)
        _nav(self.conn, "H", "2026-12-09", 1.060, 1.100, -3.6364)
        _ev(self.conn, "H", "dividend", "2026-12-09", cash=0.05)
        out = tr.shadow_metrics(self.conn, "H", as_of="2026-12-10")
        self.assertEqual(set(tr.MODES), {"daily_growth", "event", "accum", "price"})
        for mode in tr.MODES:
            self.assertIn(mode, out)
        # 事件口径与价格口径必须给出不同结论：分红日价格口径 −3.64%，事件口径 +0.91%
        self.assertGreater(out["event"]["total_return_pct"], out["price"]["total_return_pct"])


class EvidencePriorityTest(unittest.TestCase):
    """§4 实测后重排的优先级：事件 > 累计显示分配 > 一致的增长率 > 净值水平。"""

    def setUp(self):
        self.conn = _conn()

    def tearDown(self):
        self.conn.close()

    def test_sparse_fund_growth_zero_does_not_flatten_real_move(self):
        # 定开基金两次开放之间：净值 +5%，供应商 growth_pct 写 0.0，累计同步变动
        _nav(self.conn, "S", "2026-10-09", 1.200, 1.500, 0.0)
        _nav(self.conn, "S", "2026-10-16", 1.260, 1.560, 0.0)
        s = tr.build_returns(self.conn, "S", as_of="2026-12-10", mode="event")
        self.assertEqual(s.basis, [tr.BASIS_PRICE_LEVEL])
        self.assertAlmostEqual(s.returns[0], 0.05, places=12)

    def test_accum_mismatch_marks_distribution(self):
        # 单位净值 −17.29%，累计只 +0.0001 → 是份额折算/分配，不是亏损
        _nav(self.conn, "T", "2026-10-15", 1.3067, 1.3067, 0.0)
        _nav(self.conn, "T", "2026-10-16", 1.0808, 1.3068, 0.01)
        s = tr.build_returns(self.conn, "T", as_of="2026-12-10", mode="event")
        self.assertEqual(s.basis, [tr.BASIS_ACCUM])
        self.assertAlmostEqual(s.returns[0], 0.0001 / 1.3067, places=12)

    def test_growth_without_acc_is_flagged_unverified(self):
        _nav(self.conn, "U", "2026-12-08", 1.000, None, 0.0)
        _nav(self.conn, "U", "2026-12-09", 1.005, None, 0.5)
        s = tr.build_returns(self.conn, "U", as_of="2026-12-10", mode="event")
        self.assertEqual(s.basis, [tr.BASIS_GROWTH_UNVERIFIED])

    def test_weekly_zero_growth_is_treated_as_missing(self):
        # 008012：周更基金 growth_pct 全年为 0.0，每周净值实际 +0.09%
        _nav(self.conn, "Y", "2026-12-04", 1.0036, 1.0036, 0.0)
        _nav(self.conn, "Y", "2026-12-11", 1.0045, 1.0045, 0.0)
        s = tr.build_returns(self.conn, "Y", as_of="2026-12-11", mode="event")
        self.assertEqual(s.basis, [tr.BASIS_PRICE_LEVEL])
        self.assertAlmostEqual(s.returns[0], 1.0045 / 1.0036 - 1.0, places=12)

    def test_event_attaches_to_weekly_leg_containing_ex_date(self):
        # 周更基金：除息日 2026-12-09 不是观测日，事件必须归到 12-04→12-11 这笔
        _nav(self.conn, "X", "2026-12-04", 1.200, 1.200, 0.0)
        _nav(self.conn, "X", "2026-12-11", 1.160, 1.200, 0.0)
        _ev(self.conn, "X", "dividend", "2026-12-09", cash=0.05)
        s = tr.build_returns(self.conn, "X", as_of="2026-12-11", mode="event")
        self.assertEqual(s.basis, [tr.BASIS_EVENT])
        self.assertEqual(s.events_applied, 1)
        self.assertEqual(s.events_orphan, 0)
        self.assertAlmostEqual(s.returns[0], (1.160 + 0.05) / 1.200 - 1.0, places=12)

    def test_implausible_accum_reset_does_not_wipe_returns(self):
        # 007488：累计净值被供应商重置（1.1505→0.1279），净值本身只 +0.06%
        _nav(self.conn, "W", "2026-03-02", 1.0226, 1.1505, 0.0)
        _nav(self.conn, "W", "2026-06-30", 1.0232, 0.1279, 0.0587)
        s = tr.build_returns(self.conn, "W", as_of="2026-12-10", mode="event")
        self.assertEqual(s.basis, [tr.BASIS_PRICE_ANOMALY])
        self.assertAlmostEqual(s.returns[0], 1.0232 / 1.0226 - 1.0, places=12)

    def test_registered_event_beats_accum_evidence(self):
        # 分红 0.05：单位 1.100→1.060、累计不变，事件口径与累计口径应同时给出 +0.91%
        _nav(self.conn, "V", "2026-12-08", 1.100, 1.100, 0.0)
        _nav(self.conn, "V", "2026-12-09", 1.060, 1.100, -3.6364)
        _ev(self.conn, "V", "dividend", "2026-12-09", cash=0.05)
        s = tr.build_returns(self.conn, "V", as_of="2026-12-10", mode="event")
        self.assertEqual(s.basis, [tr.BASIS_EVENT])


if __name__ == "__main__":
    unittest.main()
