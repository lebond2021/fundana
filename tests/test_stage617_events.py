"""Stage 6.17 F-94：真实公司行为事件进入收益链（窗口级 + 指标级）。"""
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from fundana import db
from fundana.metrics import engine, window as window_mod

R = window_mod.NavRow


class StubCfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "6.17.0"

    def get(self, *keys, default=None):
        return default


def _days(n, start=None):
    s = date.fromisoformat(start or (date.today() - timedelta(days=n - 1)).isoformat())
    return [(s + timedelta(days=i)).isoformat() for i in range(n)]


class EventReturnTest(unittest.TestCase):
    def test_dividend_day_uses_cash_amount(self):
        days = _days(3)
        rows = [R(days[0], 1.0000, 1.0000, None),
                R(days[1], 0.9500, 1.0000, None),
                R(days[2], 0.9510, 1.0010, None)]
        ev = {days[1]: (0.05, 1.0)}
        win = window_mod.build_window(rows, 365, days[2], 7, None)
        returns, _basis, _proxy = window_mod.resolve_returns(win, None, ev)
        self.assertEqual(len(returns), 2)
        self.assertAlmostEqual(returns[0], 0.0, places=9)   # 分红 0.05 抵掉 5% 除息
        self.assertAlmostEqual(returns[1], 0.0010, places=9)   # 无 growth → 累计口径
        self.assertEqual(win.event_returns, 1)

    def test_without_event_accum_heuristic_still_used(self):
        days = _days(2)
        rows = [R(days[0], 1.0, 1.0, None), R(days[1], 0.95, 1.0, None)]
        win = window_mod.build_window(rows, 365, days[1], 7, None)
        returns, _basis, _p = window_mod.resolve_returns(win, None, {})
        self.assertAlmostEqual(returns[0], 0.0, places=9)
        self.assertEqual(win.event_returns, 0)

    def test_split_event_neutralizes_nav_halving(self):
        days = _days(2)
        rows = [R(days[0], 2.0, 2.0, None), R(days[1], 1.0, 1.0, None)]
        ev = {days[1]: (0.0, 2.0)}
        win = window_mod.build_window(rows, 365, days[1], 7, None)
        returns, _b, _p = window_mod.resolve_returns(win, None, ev)
        self.assertAlmostEqual(returns[0], 0.0, places=9)
        self.assertEqual(win.event_returns, 1)

    def test_orphan_event_is_counted_not_applied(self):
        days = _days(3)
        rows = [R(days[0], 1.0, 1.0, None), R(days[1], 1.01, 1.01, None),
                R(days[2], 1.02, 1.02, None)]
        ev = {"2000-01-01": (0.03, 1.0)}
        win = window_mod.build_window(rows, 365, days[2], 7, None)
        returns, _b, _p = window_mod.resolve_returns(win, None, ev)
        self.assertEqual(win.event_returns, 0)
        self.assertEqual(win.events_orphan, 1)
        self.assertAlmostEqual(returns[0], 0.01, places=9)


class EngineEventTest(unittest.TestCase):
    """指标级：分红日不再被算成亏损，且事件证据写进 undefined_reasons。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)
        self.as_of = db.today_cn()
        end = date.fromisoformat(self.as_of)
        g = 0.0002
        unit = acc = 1.0
        rows = []
        self.ex_date = (end - timedelta(days=120)).isoformat()
        for i in range(420, 0, -1):
            d = (end - timedelta(days=i)).isoformat()
            unit *= (1 + g)
            acc *= (1 + g)
            if d == self.ex_date:
                unit -= 0.02          # 除息：单位净值下跌 2 分
            rows.append(("990001", d, round(unit, 6), round(acc, 6), g * 100, "test"))
        self.conn.executemany(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct,"
            " nav_source) VALUES(?,?,?,?,?,?)", rows)
        self.conn.execute(
            "INSERT INTO fund_corporate_action(event_id, fcode, event_type, ex_date,"
            " cash_per_unit, split_factor, source, observed_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            ("e1", "990001", "dividend", self.ex_date, 0.02, 1.0, "em_pzd", db.now_iso()))
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_metric_rows_carry_event_evidence(self):
        out = engine.compute_fund(self.conn, self.cfg, "990001", self.as_of, dry_run=True)
        self.assertTrue(out["ok"])
        year = out["dry"][365]
        self.assertIn("event_returns:1", year["undefined_reasons"])
        # 420 天全为 +0.02%/日，除息日被事件还原后总收益仍应约为复利结果
        expect = ((1 + 0.0002) ** year["n_obs"] - 1) * 100
        self.assertAlmostEqual(year["total_return_pct"], expect, places=1)


if __name__ == "__main__":
    unittest.main()
