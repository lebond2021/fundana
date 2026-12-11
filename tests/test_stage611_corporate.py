"""P0-2：公司行为事件最小模型的解析、幂等与 raw 回填。"""
import gzip
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fundana import corporate
from fundana.fetch import parsers
from fundana.fetch.http import FetchResult

DDL = """
CREATE TABLE src_pzd_profile(code TEXT, business_date TEXT, observed_at TEXT,
  nav_points INTEGER, acc_points INTEGER, raw_sha256 TEXT, payload TEXT,
  PRIMARY KEY(code, business_date));
CREATE TABLE fund_corporate_action(
  event_id TEXT PRIMARY KEY, fcode TEXT NOT NULL, event_type TEXT NOT NULL,
  ex_date TEXT NOT NULL, announced_at TEXT, cash_per_unit REAL, split_factor REAL,
  unit_basis TEXT NOT NULL DEFAULT 'pre_split', source TEXT NOT NULL, raw_sha256 TEXT,
  observed_at TEXT NOT NULL, available_at TEXT,
  verification_status TEXT NOT NULL DEFAULT 'VENDOR_DECLARED',
  revision INTEGER NOT NULL DEFAULT 1, supersedes_event_id TEXT, note TEXT,
  UNIQUE(fcode, event_type, ex_date, source));
CREATE TABLE fund_corporate_action_state(fcode TEXT PRIMARY KEY, checked_at TEXT NOT NULL,
  status TEXT NOT NULL, n_events INTEGER NOT NULL DEFAULT 0, nav_points INTEGER, detail TEXT);
"""


def pzd_text(points, acc):
    import json
    return ('var fS_name = "样本";var Data_netWorthTrend = %s;var Data_ACWorthTrend = %s;'
            % (json.dumps(points), json.dumps(acc)))


D1, D2, D3 = 1790000000000, 1790086400000, 1790172800000


class EventsFromTextTest(unittest.TestCase):
    def test_dividend_amount_derived_from_acc_nav(self):
        # 第2日：单位 1.0000（前一日 1.0100，-1%），累计 1.1000（前一日 1.1100，-0.9% 之外）
        # acc 口径：acc = nav + 累计分红，除息日 Δacc − Δnav = 每份现金
        points = [{"x": D1, "y": 1.0100, "equityReturn": 0.1},
                  {"x": D2, "y": 1.0000, "equityReturn": -0.99, "unitMoney": "分红：每10份派现金元"}]
        acc = [[D1, 1.1100], [D2, 1.1200]]
        evs = corporate.events_from_text(pzd_text(points, acc))
        self.assertEqual(len(evs), 1)
        ev = evs[0]
        self.assertEqual(ev["event_type"], "dividend")
        self.assertEqual(ev["ex_date"], "2026-09-22")
        # Δacc 0.0100，Δnav -0.0100 → 现金 0.0200
        self.assertAlmostEqual(ev["cash_per_unit"], 0.02, places=6)
        self.assertEqual(ev["verification_status"], "VENDOR_CONSISTENT")

    def test_non_positive_derived_amount_is_conflict(self):
        points = [{"x": D1, "y": 1.0100}, {"x": D2, "y": 1.0000, "unitMoney": "分红：每10份派现金元"}]
        acc = [[D1, 1.1000], [D2, 1.0900]]
        evs = corporate.events_from_text(pzd_text(points, acc))
        self.assertEqual(evs[0]["verification_status"], "CONFLICT")
        self.assertLessEqual(evs[0]["cash_per_unit"], 0)

    def test_split_marker_is_vendor_declared(self):
        points = [{"x": D1, "y": 1.0000},
                  {"x": D2, "y": 0.5000, "unitMoney": "拆分：每份份额分拆2份"}]
        acc = [[D1, 1.2000], [D2, 1.2000]]
        evs = corporate.events_from_text(pzd_text(points, acc))
        self.assertEqual(evs[0]["event_type"], "split")
        # 净值 1.0 → 0.5 是"每份分拆 2 份"，factor 记**份额倍数** 2.0（不是净值倍数 0.5）
        self.assertAlmostEqual(evs[0]["split_factor"], 2.0, places=6)
        self.assertEqual(evs[0]["verification_status"], "VENDOR_DECLARED")

    def test_arithmetic_split_without_marker_is_derived(self):
        points = [{"x": D1, "y": 1.0000}, {"x": D2, "y": 0.2000}]
        acc = [[D1, 1.0000], [D2, 1.0000]]
        evs = corporate.events_from_text(pzd_text(points, acc))
        self.assertEqual(evs[0]["event_type"], "split")
        self.assertEqual(evs[0]["verification_status"], "DERIVED_SERIES")
        self.assertAlmostEqual(evs[0]["split_factor"], 5.0, places=6)

    def test_no_marker_no_event(self):
        points = [{"x": D1, "y": 1.0000}, {"x": D2, "y": 1.0005}]
        acc = [[D1, 1.0000], [D2, 1.0005]]
        self.assertEqual(corporate.events_from_text(pzd_text(points, acc)), [])


class WriteActionsTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(DDL)

    def tearDown(self):
        self.conn.close()

    def test_idempotent_and_revision(self):
        ev = {"event_type": "dividend", "ex_date": "2026-09-23", "cash_per_unit": 0.02,
              "split_factor": None, "verification_status": "VENDOR_CONSISTENT"}
        first = corporate.write_actions(self.conn, "003155", [ev], "sha1", "2026-12-11")
        self.assertEqual(first["inserted"], 1)
        again = corporate.write_actions(self.conn, "003155", [ev], "sha1", "2026-12-11")
        self.assertEqual((again["inserted"], again["updated"]), (0, 0))
        n = self.conn.execute("SELECT COUNT(*) FROM fund_corporate_action").fetchone()[0]
        self.assertEqual(n, 1)
        changed = dict(ev, cash_per_unit=0.03)
        upd = corporate.write_actions(self.conn, "003155", [changed], "sha2", "2026-12-12")
        self.assertEqual(upd["updated"], 1)
        row = self.conn.execute("SELECT cash_per_unit, revision FROM fund_corporate_action").fetchone()
        self.assertAlmostEqual(row["cash_per_unit"], 0.03)
        self.assertEqual(row["revision"], 2)


class BackfillFromRawTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(DDL)
        self.tmp = tempfile.mkdtemp()
        self.sha = "ab" + "0" * 62
        d = Path(self.tmp) / "ab"
        d.mkdir(parents=True)
        points = [{"x": D1, "y": 1.0100}, {"x": D2, "y": 1.0000, "unitMoney": "分红：每10份派现金元"}]
        acc = [[D1, 1.1100], [D2, 1.1200]]
        with gzip.open(d / (self.sha + ".gz"), "wt", encoding="utf-8") as fh:
            fh.write(pzd_text(points, acc))
        self.conn.execute(
            "INSERT INTO src_pzd_profile(code, business_date, observed_at, nav_points,"
            " acc_points, raw_sha256, payload) VALUES('003155','2026-12-11','x',2,2,?,'')",
            (self.sha,))
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def test_backfill_uses_raw_without_network(self):
        out = corporate.backfill(self.conn, ["003155"], business_date="2026-12-11",
                                 raw_root=Path(self.tmp), fetcher=None)
        self.assertEqual(out["from_raw"], 1)
        self.assertEqual(out["from_net"], 0)
        self.assertEqual(out["events"], 1)
        st = self.conn.execute("SELECT status FROM fund_corporate_action_state").fetchone()
        self.assertEqual(st["status"], "events_found")

    def test_missing_raw_is_not_no_event(self):
        out = corporate.backfill(self.conn, ["003155"], business_date="2026-12-11",
                                 raw_root=Path(self.tmp) / "nowhere", fetcher=None)
        self.assertEqual(out["raw_missing"], 1)
        self.assertEqual(out["fail"], 1)
        n = self.conn.execute("SELECT COUNT(*) FROM fund_corporate_action_state").fetchone()[0]
        self.assertEqual(n, 0)


if __name__ == "__main__":
    unittest.main()
