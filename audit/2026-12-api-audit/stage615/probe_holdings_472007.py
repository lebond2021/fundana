
import sqlite3, json
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
F='472007'
print('--- by period ---')
for r in c.execute("""
SELECT report_period, COUNT(*) n, COUNT(DISTINCT bond_name) uniq_name, COUNT(DISTINCT bond_code) uniq_code,
       ROUND(SUM(pct_nav),4) sum_pct, ROUND(MIN(pct_nav),4) mn, ROUND(MAX(pct_nav),4) mx
FROM fund_holding_bond WHERE fcode=? GROUP BY report_period ORDER BY report_period""", (F,)):
    print(dict(r))
print('--- by bond_class ---')
for r in c.execute("SELECT bond_class, COUNT(*) n, ROUND(SUM(pct_nav),4) s FROM fund_holding_bond WHERE fcode=? GROUP BY bond_class ORDER BY s DESC", (F,)):
    print(dict(r))
print('--- max pct rows ---')
for r in c.execute("SELECT report_period,bond_code,bond_name,pct_nav,market_value_wan,bond_class FROM fund_holding_bond WHERE fcode=? ORDER BY pct_nav DESC LIMIT 15", (F,)):
    print(dict(r))
print('--- duplicate bond within period ---')
for r in c.execute("""SELECT report_period, bond_code, COUNT(*) n, ROUND(SUM(pct_nav),4) s FROM fund_holding_bond WHERE fcode=? GROUP BY report_period, bond_code HAVING n>1 ORDER BY n DESC LIMIT 10""", (F,)):
    print(dict(r))
print('--- global: how many funds have period sum>110 ---')
for r in c.execute("""SELECT report_period, COUNT(*) funds FROM (SELECT fcode, report_period, SUM(pct_nav) s FROM fund_holding_bond GROUP BY fcode, report_period HAVING s>110) GROUP BY report_period ORDER BY report_period DESC LIMIT 12"""):
    print(dict(r))
print('--- global worst sums ---')
for r in c.execute("""SELECT fcode, report_period, ROUND(SUM(pct_nav),2) s, COUNT(*) n FROM fund_holding_bond GROUP BY fcode, report_period ORDER BY s DESC LIMIT 12"""):
    print(dict(r))
