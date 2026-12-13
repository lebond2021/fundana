"""F-110：持仓披露口径（complete / top5_partial）+ 缺失不等于 0。"""
import json
import pathlib
import sqlite3
import unittest

from fundana import holdings_evidence as H
from fundana import risk_gate

ROOT = pathlib.Path(__file__).resolve().parents[1]
MIG = ROOT / "fundana" / "migrations" / "0068_holdings_scope_ledger.sql"

SCHEMA = """
CREATE TABLE fund(fcode TEXT PRIMARY KEY, name TEXT, estab_date TEXT);
CREATE TABLE fund_style(fcode TEXT PRIMARY KEY, style_code TEXT);
CREATE TABLE fund_holding_bond(fcode TEXT, report_period TEXT, bond_code TEXT,
                               bond_name TEXT, pct_nav REAL, bond_class TEXT);
CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL, acc_nav REAL);
CREATE TABLE src_pzd_profile(code TEXT, business_date TEXT, asset_alloc_json TEXT);
CREATE TABLE src_zqcc_holding(code TEXT, report_period TEXT, observed_at TEXT,
                               bond_code TEXT, bond_name TEXT, pct_nav REAL,
                               market_value_wan REAL, raw_sha256 TEXT);
"""

ALLOC = json.dumps({"series": [
    {"name": "股票占净比", "data": [0.0]},
    {"name": "债券占净比", "data": [95.59]},
    {"name": "现金占净比", "data": [0.0]},
]}, ensure_ascii=False)

# 016662 的真实形状：Q3 只披露 5 行、合计 20.68%；Q2 也只有 5 行但含 1 只转债 5.31%。
Q3_ROWS = [("240001", "23国债01", 6.12, "rate"),
           ("102000", "23工行二级资本债01", 4.90, "credit"),
           ("102001", "24建行二级资本债02", 4.05, "credit"),
           ("102002", "24农行永续债01", 3.20, "credit"),
           ("102003", "24中信银行二级01", 2.41, "credit")]
Q2_ROWS = [("240002", "23国债02", 8.00, "rate"),
           ("110059", "兴业转债", 5.31, "convertible"),
           ("102010", "24中行二级资本债01", 5.00, "credit"),
           ("102011", "24交行二级资本债02", 4.50, "credit"),
           ("102012", "24浦发银行二级01", 3.87, "credit")]


class Base(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.executescript(MIG.read_text(encoding="utf-8"))

    def tearDown(self):
        self.conn.close()

    def fund(self, code="016662", style="bond_pure", estab="2020-01-01"):
        self.conn.execute("INSERT INTO fund VALUES(?,?,?)", (code, "测试纯债", estab))
        self.conn.execute("INSERT INTO fund_style VALUES(?,?)", (code, style))
        self.conn.execute("INSERT INTO src_pzd_profile VALUES(?,?,?)",
                          (code, "2026-09-30", ALLOC))

    def rows(self, rows, code="016662", period="2026Q3"):
        self.conn.executemany(
            "INSERT INTO fund_holding_bond VALUES(?,?,?,?,?,?)",
            [(code, period, b, n, p, c) for b, n, p, c in rows])


class ClassifyScopeTest(unittest.TestCase):
    def test_complete_when_sum_matches_bond_alloc(self):
        self.assertEqual(H.classify_scope(8, 96.0, 95.59)[0], H.SCOPE_COMPLETE)

    def test_top5_partial_when_sum_far_below_alloc(self):
        scope, basis = H.classify_scope(5, 20.68, 95.59)
        self.assertEqual(scope, H.SCOPE_PARTIAL)
        self.assertIn("sum/alloc", basis)

    def test_suspect_sum(self):
        self.assertEqual(H.classify_scope(16, 167.14, 106.67)[0], H.SCOPE_SUSPECT)

    def test_unknown_without_alloc(self):
        self.assertEqual(H.classify_scope(3, 20.0, None)[0], H.SCOPE_UNKNOWN)


class EvidenceTest(Base):
    def test_carries_observed_convertible_from_previous_period(self):
        self.fund()
        self.rows(Q3_ROWS)
        self.rows(Q2_ROWS, period="2026Q2")
        ev = H.evidence(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind,
                        bond_alloc_pct=95.59)
        self.assertTrue(ev["available"])
        self.assertEqual(ev["report_period"], "2026Q3")
        self.assertEqual(ev["scope"], H.SCOPE_PARTIAL)
        self.assertTrue(ev["scope_limited"])
        self.assertFalse(ev["certified_absence"])
        self.assertEqual(ev["classes"]["convertible"]["basis"], "observed")
        self.assertAlmostEqual(ev["classes"]["convertible"]["pct"], 5.31)
        self.assertEqual(ev["classes"]["convertible"]["period"], "2026Q2")

    def test_unproven_not_zero_when_never_seen(self):
        self.fund()
        self.rows(Q3_ROWS)
        ev = H.evidence(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind,
                        bond_alloc_pct=95.59)
        self.assertEqual(ev["classes"]["convertible"], {"pct": 0.0, "basis": "unproven",
                                                        "period": None})

    def test_suspect_period_is_skipped(self):
        self.fund()
        self.rows(Q3_ROWS + [("B9", "混写行", 146.46, "credit")])   # 合计 167.14 -> suspect
        self.rows(Q2_ROWS, period="2026Q2")
        ev = H.evidence(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind,
                        bond_alloc_pct=95.59)
        # 取数期退到非 suspect 期，但"最新一期不可用"这件事必须看得见
        self.assertEqual(ev["scope"], H.SCOPE_PARTIAL)
        self.assertEqual(ev["report_period"], "2026Q2")
        self.assertEqual(ev["latest_period"], "2026Q3")
        self.assertEqual(ev["latest_scope"], H.SCOPE_SUSPECT)
        self.assertEqual([x["report_period"] for x in ev["suspect_periods"]], ["2026Q3"])
        self.assertAlmostEqual(ev["classes"]["convertible"]["pct"], 5.31)

    def test_undisclosed_quarter_is_not_used(self):
        self.fund()
        self.rows(Q3_ROWS)
        ev = H.evidence(self.conn, "016662", "2026-10-05", kind=risk_gate.bond_kind,
                        bond_alloc_pct=95.59)
        self.assertFalse(ev["available"])
        self.assertEqual(ev["reason"], "no_holdings")

    def test_complete_disclosure_certifies_absence(self):
        self.fund()
        wide = Q3_ROWS + [("240003", "23国债03", 20.0, "rate"),
                          ("240004", "22国债04", 20.0, "rate"),
                          ("240005", "21国债05", 20.0, "rate"),
                          ("240006", "20国债06", 15.0, "rate")]
        self.rows(wide)
        ev = H.evidence(self.conn, "016662", "2026-12-13", kind=risk_gate.bond_kind,
                        bond_alloc_pct=95.59)
        self.assertEqual(ev["scope"], H.SCOPE_COMPLETE)
        self.assertTrue(ev["certified_absence"])
        self.assertEqual(ev["classes"]["convertible"]["basis"], "complete")


class RiskGateScopeTest(Base):
    def test_fake_pass_is_closed(self):
        """清理掉混写行后，Q3 top-5 没有转债，但 Q2 观测到 5.31% -> 必须重新拦住。"""
        self.fund()
        self.rows(Q3_ROWS)
        self.rows(Q2_ROWS, period="2026Q2")
        r = risk_gate.assess(self.conn, "016662", "bond_pure", "2026-12-13")
        self.assertTrue(r["summary"]["blocked"])
        self.assertIn("convertible", r["summary"]["blocked_flags"])
        cb = next(f for f in r["flags"] if f["code"] == "convertible")
        self.assertAlmostEqual(cb["value"], 5.31)
        self.assertIn("下界", cb["detail"])

    def test_scope_flag_is_watch_not_block(self):
        self.fund()
        self.rows(Q3_ROWS)
        r = risk_gate.assess(self.conn, "016662", "bond_pure", "2026-12-13")
        codes = {f["code"]: f for f in r["flags"]}
        self.assertEqual(codes["holdings_scope"]["status"], "watch")
        self.assertEqual(r["summary"]["holdings_scope"], H.SCOPE_PARTIAL)
        self.assertEqual(r["summary"]["holdings_basis"], "lower_bound")
        self.assertNotIn("holdings_scope", r["summary"]["blocked_flags"])

    def test_complete_disclosure_has_no_scope_flag(self):
        self.fund()
        self.rows(Q3_ROWS + [("240003", "23国债03", 20.0, "rate"),
                             ("240004", "22国债04", 20.0, "rate"),
                             ("240005", "21国债05", 20.0, "rate"),
                             ("240006", "20国债06", 15.0, "rate")])
        r = risk_gate.assess(self.conn, "016662", "bond_pure", "2026-12-13")
        self.assertNotIn("holdings_scope", [f["code"] for f in r["flags"]])
        self.assertEqual(r["summary"]["holdings_basis"], "complete")
        self.assertTrue(r["summary"]["certified_absence"])

    def test_missing_holdings_still_blocks_pure_bond(self):
        self.fund()
        r = risk_gate.assess(self.conn, "016662", "bond_pure", "2026-12-13")
        self.assertTrue(r["summary"]["blocked"])
        self.assertIn("holdings_required", r["summary"]["blocked_flags"])


class LedgerTest(Base):
    def setUp(self):
        super().setUp()
        self.fund()
        self.rows(Q3_ROWS)
        self.conn.execute("INSERT INTO src_zqcc_holding VALUES(?,?,?,?,?,?,?,?)",
                          ("016662", "2026Q3", "2026-12-11T09:33:00+08:00", "240001",
                           "23国债01", 6.12, 100.0, "sha-a"))

    def test_idempotent_and_versioned(self):
        r1 = H.record_disclosure(self.conn, "016662", "2026Q3", scope=H.SCOPE_PARTIAL,
                                 n_holdings=5, sum_pct=20.68, bond_alloc_pct=95.59,
                                 observed_at="2026-12-11T09:33:00+08:00",
                                 raw_sha256="sha-a", now="2026-12-13T00:00:00+08:00")
        self.assertTrue(r1["written"])
        self.assertFalse(r1["revision"])
        r2 = H.record_disclosure(self.conn, "016662", "2026Q3", scope=H.SCOPE_PARTIAL,
                                 n_holdings=5, sum_pct=20.68, bond_alloc_pct=95.59,
                                 observed_at="2026-12-11T09:33:00+08:00",
                                 raw_sha256="sha-a", now="2026-12-13T00:00:00+08:00")
        self.assertFalse(r2["written"])
        r3 = H.record_disclosure(self.conn, "016662", "2026Q3", scope=H.SCOPE_COMPLETE,
                                 n_holdings=9, sum_pct=95.0, bond_alloc_pct=95.59,
                                 observed_at="2026-12-12T09:33:00+08:00",
                                 raw_sha256="sha-b", now="2026-12-13T00:00:00+08:00")
        self.assertTrue(r3["written"])
        self.assertTrue(r3["revision"])
        n = self.conn.execute("SELECT COUNT(*) FROM fund_holding_disclosure_version"
                              ).fetchone()[0]
        self.assertEqual(n, 2)
        cur = self.conn.execute("SELECT scope, n_holdings, first_seen_at"
                                " FROM fund_holding_disclosure").fetchone()
        self.assertEqual((cur[0], cur[1]), (H.SCOPE_COMPLETE, 9))
        self.assertEqual(cur[2], "2026-12-13T00:00:00+08:00")


class CliTest(unittest.TestCase):
    def test_parser_has_holdings_scope(self):
        from fundana.cli import build_parser
        args = build_parser().parse_args(["holdings-scope", "--codes", "016662",
                                          "--dry-run"])
        self.assertEqual(args.func.__name__, "cmd_holdings_scope")


if __name__ == "__main__":
    unittest.main()
