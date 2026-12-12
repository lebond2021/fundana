
import sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
print('--- global per-period sum distribution (all funds) ---')
for r in c.execute("""
SELECT report_period, COUNT(*) n_funds,
  SUM(CASE WHEN s>110 THEN 1 ELSE 0 END) over110,
  SUM(CASE WHEN s>150 THEN 1 ELSE 0 END) over150,
  ROUND(AVG(s),2) avg_s, ROUND(MIN(s),2) mn, ROUND(MAX(s),2) mx
FROM (SELECT fcode, report_period, SUM(pct_nav) s FROM fund_holding_bond GROUP BY fcode, report_period)
GROUP BY report_period ORDER BY report_period DESC LIMIT 8""") :
    print(dict(r))
print('--- 001086 2022Q4 rows ---')
for r in c.execute("SELECT * FROM fund_holding_bond WHERE fcode='001086' AND report_period='2022Q4'"):
    print(dict(r))
print('--- 002586 2023Q2 top rows ---')
for r in c.execute("SELECT bond_code,bond_name,pct_nav,market_value_wan,bond_class FROM fund_holding_bond WHERE fcode='002586' AND report_period='2023Q2' ORDER BY pct_nav DESC LIMIT 8"):
    print(dict(r))
print('--- 2026Q3 sum>110 sample 10 funds with detail ---')
rows=list(c.execute("""SELECT fcode, ROUND(SUM(pct_nav),2) s, COUNT(*) n FROM fund_holding_bond WHERE report_period='2026Q3' GROUP BY fcode HAVING s>110 ORDER BY s DESC LIMIT 10"""))
for r in rows: print(dict(r))
if rows:
    f0=rows[0]['fcode']
    print('--- detail for', f0)
    for r in c.execute("SELECT bond_code,bond_name,pct_nav,market_value_wan,bond_class FROM fund_holding_bond WHERE fcode=? AND report_period='2026Q3' ORDER BY pct_nav DESC", (f0,)):
        print(dict(r))
print('--- src_zqcc_holding columns ---')
for r in c.execute("PRAGMA table_info(src_zqcc_holding)"): print(r['name'], r['type'])
