
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print('--- 2026Q3 dup check ---')
for r in c.execute("""SELECT cnt, count(*) FROM (
  SELECT fcode,bond_code,count(*) cnt FROM fund_holding_bond WHERE report_period='2026Q3' GROUP BY 1,2) GROUP BY cnt ORDER BY cnt"""):
    print(tuple(r))
print('rows total', c.execute("SELECT count(*) FROM fund_holding_bond WHERE report_period='2026Q3'").fetchone()[0])
print('distinct fcode,bond', c.execute("SELECT count(*) FROM (SELECT DISTINCT fcode,bond_code FROM fund_holding_bond WHERE report_period='2026Q3')").fetchone()[0])
print('--- src_zqcc_holding cols/counts ---')
print([x[1] for x in c.execute("PRAGMA table_info(src_zqcc_holding)")])
print('rows', c.execute("SELECT count(*) FROM src_zqcc_holding").fetchone()[0])
for r in c.execute("SELECT report_period,count(*),count(DISTINCT fcode) FROM src_zqcc_holding GROUP BY 1 ORDER BY 1 DESC LIMIT 6"):
    print(tuple(r))
print('--- fund_coverage cols ---')
print([x[1] for x in c.execute("PRAGMA table_info(fund_coverage)")])
print('--- raw_object cols/count ---')
print([x[1] for x in c.execute("PRAGMA table_info(raw_object)")])
print('raw rows', c.execute("SELECT count(*) FROM raw_object").fetchone()[0])
