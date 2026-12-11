"""F-72：债券持仓跨季度污染（parse_zqcc 混季）的修复与 canonical 重写。

生产证据：2026Q3 有 147,513 行，其中 66,017 行与更早期间完全相同三元组（5,450 只）；
003155/019792 的 99.57% 是「Q3 单行 + Q1 旧行」混写的结果。
"""
import sqlite3
import unittest

from fundana import collect, holdings_repair
from fundana.fetch import parsers
from fundana.fetch.http import FetchResult

DDL = """
CREATE TABLE src_zqcc_holding(code TEXT, report_period TEXT, observed_at TEXT,
  bond_code TEXT, bond_name TEXT, pct_nav REAL, market_value_wan REAL, raw_sha256 TEXT,
  PRIMARY KEY(code, report_period, bond_code));
CREATE TABLE fund_holding_bond(fcode TEXT, report_period TEXT, bond_code TEXT,
  bond_name TEXT, pct_nav REAL, market_value_wan REAL, bond_class TEXT, raw_sha256 TEXT,
  PRIMARY KEY(fcode, report_period, bond_code));
"""

Q3 = """<div class='box'><div class='boxitem w790'><h4 class='t'><label class='left'>
<a href='#'>中加丰尚纯债债券A</a>&nbsp;&nbsp;2026年3季度债券投资明细</label><label class='right'>
截止至：<font class='px12'>2026-09-30</font></label></h4><div class='space0'></div>
<table class='w782 comm tzxq'><thead><tr><th class='first'>序号</th><th>债券代码</th>
<th>债券名称</th><th>占净值比例</th><th class='last'>持仓市值（万元）</th></tr></thead><tbody>
<tr><td>1</td><td>019792</td><td class='tol'>25国债19</td><td class='tor'>99.57%</td><td class='tor'>445.88</td></tr>
</tbody></table></div></div>"""

Q2 = """<div class='box'><div class='boxitem w790'><h4 class='t'><label class='left'>
<a href='#'>中加丰尚纯债债券A</a>&nbsp;&nbsp;2026年2季度债券投资明细</label><label class='right'>
截止至：<font class='px12'>2026-06-30</font></label></h4><div class='space0'></div>
<table class='w782 comm tzxq'><thead><tr><th class='first'>序号</th><th>债券代码</th>
<th>债券名称</th><th>占净值比例</th><th class='last'>持仓市值（万元）</th></tr></thead><tbody>
<tr><td>1</td><td>220210</td><td class='tol'>22国开10</td><td class='tor'>11.54%</td><td class='tor'>17299.44</td></tr>
</tbody></table></div></div>"""


def payload(*blocks):
    return 'var apidata={ content:"%s", arryear:[2026] };' % "".join(blocks)


class FakeFetcher:
    def __init__(self, conn, text):
        self.conn = conn
        self.text = text
        self.calls = []

    def get(self, source_id, key=None, **kwargs):
        self.calls.append((source_id, key, kwargs))
        return FetchResult(source_id, key, "u", 200, self.text, "sha-72", True, "ok")

    def mark_business_failure(self, result, status, message):
        raise AssertionError("不应失败：%s" % message)


class ParseZqccBlocksTest(unittest.TestCase):
    def test_blocks_carry_own_period(self):
        parsed = parsers.parse_zqcc(payload(Q3, Q2))
        self.assertEqual(parsed["n_blocks"], 2)
        self.assertEqual([b["period"] for b in parsed["blocks"]], ["2026Q3", "2026Q2"])
        self.assertEqual(parsed["period"], "2026Q3")
        self.assertEqual([r["bond_code"] for r in parsed["rows"]], ["019792"])

    def test_year_parser_unchanged(self):
        parsed = parsers.parse_zqcc_year(payload(Q3, Q2))
        self.assertEqual(len(parsed["blocks"]), 2)

    def test_single_block_page_still_works(self):
        parsed = parsers.parse_zqcc(payload(Q3))
        self.assertEqual(parsed["n_blocks"], 1)
        self.assertEqual(parsed["rows"][0]["pct_nav"], 99.57)
        self.assertEqual(parsed["rows"][0]["market_value_wan"], 445.88)


class CollectZqccOneTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(DDL)

    def tearDown(self):
        self.conn.close()

    def test_quarters_are_not_mixed(self):
        fetcher = FakeFetcher(self.conn, payload(Q3, Q2))
        out = collect.collect_zqcc_one(fetcher, "003155")
        self.assertTrue(out["ok"])
        self.assertEqual(out["periods"], 2)
        rows = {r["report_period"]: dict(r) for r in self.conn.execute(
            "SELECT * FROM src_zqcc_holding WHERE code='003155'")}
        self.assertEqual(rows["2026Q3"]["bond_code"], "019792")
        self.assertEqual(rows["2026Q2"]["bond_code"], "220210")
        self.assertNotIn("220210", [r["bond_code"] for r in self.conn.execute(
            "SELECT bond_code FROM src_zqcc_holding WHERE report_period='2026Q3'")])

    def test_year_replace_drops_stale_rows_of_that_period(self):
        self.conn.execute(
            "INSERT INTO src_zqcc_holding VALUES('003155','2026Q2','t','999999','旧行',5.0,1.0,'old')")
        fetcher = FakeFetcher(self.conn, payload(Q3, Q2))
        out = collect.collect_zqcc_year(fetcher, "003155", 2026, replace=True)
        self.assertEqual(out["periods"], 2)
        codes = [r["bond_code"] for r in self.conn.execute(
            "SELECT bond_code FROM src_zqcc_holding WHERE report_period='2026Q2'")]
        self.assertEqual(codes, ["220210"])


class RepairTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(DDL)
        # 污染：2026Q3 里混进一条与 2026Q1 完全相同的行
        self.conn.executemany(
            "INSERT INTO src_zqcc_holding VALUES(?,?,?,?,?,?,?,?)",
            [("003155", "2026Q1", "t", "220210", "22国开10", 11.76, 17578.97, "s1"),
             ("003155", "2026Q3", "t", "019792", "25国债19", 99.57, 445.88, "s2"),
             ("003155", "2026Q3", "t", "220210", "22国开10", 11.76, 17578.97, "s2")])
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def test_contaminated_detected(self):
        self.assertEqual(holdings_repair.contaminated_codes(self.conn), ["003155"])
        self.assertEqual(holdings_repair.contaminated_codes(self.conn, period="2026Q1"), [])

    def test_rewrite_canonical_matches_src(self):
        n = holdings_repair.rewrite_canonical(self.conn, "003155", ["2026Q1", "2026Q3"])
        self.assertEqual(n, 3)
        got = [(r["report_period"], r["bond_code"]) for r in self.conn.execute(
            "SELECT report_period, bond_code FROM fund_holding_bond"
            " WHERE fcode='003155' ORDER BY report_period, bond_code")]
        self.assertEqual(got, [("2026Q1", "220210"), ("2026Q3", "019792"),
                              ("2026Q3", "220210")])

    def test_rewrite_is_idempotent(self):
        holdings_repair.rewrite_canonical(self.conn, "003155", ["2026Q3"])
        holdings_repair.rewrite_canonical(self.conn, "003155", ["2026Q3"])
        n = self.conn.execute("SELECT COUNT(*) FROM fund_holding_bond").fetchone()[0]
        self.assertEqual(n, 2)

    def test_repair_dry_run_makes_no_requests(self):
        out = holdings_repair.repair_codes(None, self.conn, ["003155"], year=2026, dry_run=True)
        self.assertTrue(out["dry_run"])
        self.assertEqual(out["codes"], 1)


if __name__ == "__main__":
    unittest.main()
