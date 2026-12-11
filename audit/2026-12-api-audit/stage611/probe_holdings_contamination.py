"""Stage 6.11 P0-1 / F-72：债券持仓跨季度污染取证（生产只读）。

结论链：
1. 东财 type=zqcc（不带 year）一次返回最近若干季度；旧 parse_zqcc 把整段 content 的
   行全记成第一块的报告期 → Q1/Q2 行被写成 Q3。
2. 2026Q3 有 147,513 行，其中 66,017 行与更早期间完全相同 (bond_code,pct_nav,mv)
   三元组（5,450 只基金）；2026Q2 及更早只有 79–163 行，说明污染集中在最近一期。
3. 003155/2026Q3 的 019792「25国债19」99.57% / 445.88 万元 → 隐含 NAV 447.81 万，
   同基金同期其余 7 行隐含 NAV 149,379–149,839 万（真实净资产约 149.5 亿），
   99.57 实为混入的旧行/错位值，不是抄录错误。
4. L8R 风险门只读 pct_nav（不用 market_value_wan）→ 污染直接改变前十大/单一集中度，
   gen100（run 20261211T073802-screen-2e8975）11 只 L8R 拦截全部落在污染基金上；
   剔除「与更早期间完全相同的行」后多数跌破门槛（例：006896 top10 98.03→18.57）。
用法：docker exec -i fundana-api python - < probe_holdings_contamination.py
"""
import sqlite3

PUB = "19d13f5a71a5469fa7a93078370b418a"
RUN = "20261211T073802-screen-2e8975"

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row


def section(title):
    print("\n=== %s ===" % title)


section("1. 每期行数与跨期重复")
q = """
SELECT report_period, COUNT(*) rows_all,
  SUM(CASE WHEN EXISTS(SELECT 1 FROM src_zqcc_holding b WHERE b.code=a.code
       AND b.report_period<a.report_period AND b.bond_code=a.bond_code
       AND b.pct_nav=a.pct_nav AND b.market_value_wan=a.market_value_wan) THEN 1 ELSE 0 END) dup,
  SUM(CASE WHEN EXISTS(SELECT 1 FROM src_zqcc_holding b WHERE b.code=a.code
       AND b.report_period<a.report_period AND b.bond_code=a.bond_code
       AND b.pct_nav=a.pct_nav AND b.market_value_wan=a.market_value_wan) THEN 1 ELSE 0 END)
    * 1.0 / COUNT(*) pct_dup
FROM src_zqcc_holding a GROUP BY report_period ORDER BY report_period DESC LIMIT 10
"""
for r in conn.execute(q):
    print(dict(r))

section("2. 每期权重合计与隐含 NAV 比值异常")
q2 = """
WITH g AS (SELECT code, report_period, COUNT(*) n, SUM(pct_nav) sum_pct,
  MIN(CASE WHEN pct_nav>0 AND market_value_wan>0 THEN market_value_wan*100.0/pct_nav END) mn,
  MAX(CASE WHEN pct_nav>0 AND market_value_wan>0 THEN market_value_wan*100.0/pct_nav END) mx
  FROM src_zqcc_holding GROUP BY code, report_period)
SELECT report_period, COUNT(*) groups,
  SUM(CASE WHEN sum_pct>100 THEN 1 ELSE 0 END) sum_gt100,
  SUM(CASE WHEN mx>mn*5 THEN 1 ELSE 0 END) ratio_gt5
FROM g WHERE n>=2 GROUP BY report_period ORDER BY report_period DESC LIMIT 6
"""
for r in conn.execute(q2):
    print(dict(r))

section("3. 003155 / 2026Q3 原始行（隐含 NAV 反推）")
for r in conn.execute("SELECT bond_code, bond_name, pct_nav, market_value_wan,"
                      " ROUND(market_value_wan*100.0/pct_nav,1) implied_nav_wan"
                      " FROM src_zqcc_holding WHERE code='003155' AND report_period='2026Q3'"
                      " ORDER BY pct_nav DESC"):
    print(dict(r))

section("4. L8R 拦截基金：污染行剔除前后集中度")
rows = [dict(r) for r in conn.execute(
    "SELECT fcode, reason_codes_json FROM screen_decision"
    " WHERE run_id=? AND layer_reached='L8R'", (RUN,))]
print("L8R 基金数", len(rows))
print("%-8s %8s %8s %7s %7s %5s %5s %5s  %s" % (
    "fcode", "raw10", "cln10", "raw1", "cln1", "nraw", "ncln", "drop", "reason"))
for r in rows:
    f = r["fcode"]
    per = conn.execute("SELECT MAX(report_period) FROM fund_holding_bond WHERE fcode=?",
                       (f,)).fetchone()[0]
    if not per:
        print(f, "NO_HOLDINGS")
        continue
    hs = [dict(x) for x in conn.execute(
        "SELECT bond_code, pct_nav, market_value_wan FROM fund_holding_bond"
        " WHERE fcode=? AND report_period=? ORDER BY pct_nav DESC", (f, per))]
    clean = [h["pct_nav"] or 0 for h in hs if not conn.execute(
        "SELECT 1 FROM fund_holding_bond WHERE fcode=? AND report_period<? AND bond_code=?"
        " AND pct_nav=? AND market_value_wan=? LIMIT 1",
        (f, per, h["bond_code"], h["pct_nav"], h["market_value_wan"])).fetchone()]
    raw = [h["pct_nav"] or 0 for h in hs]
    print("%-8s %8.2f %8.2f %7.2f %7.2f %5d %5d %5d  %s" % (
        f, sum(sorted(raw, reverse=True)[:10]), sum(sorted(clean, reverse=True)[:10]),
        max(raw or [0]), max(clean or [0]), len(raw), len(clean), len(raw) - len(clean),
        (r["reason_codes_json"] or "")[:70]))
