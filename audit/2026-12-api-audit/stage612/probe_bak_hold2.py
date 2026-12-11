
import sqlite3, json
p=r'C:/Users/nick/Documents/fund/fund/backups/20261211T074346-daily/fundana.db'
c=sqlite3.connect('file:'+p+'?mode=ro',uri=True); c.row_factory=sqlite3.Row
print('cols fhb',[x[1] for x in c.execute("PRAGMA table_info(fund_holding_bond)")])
print('cols zqcc',[x[1] for x in c.execute("PRAGMA table_info(src_zqcc_holding)")])
print('Q3 rows',c.execute("SELECT count(*) FROM fund_holding_bond WHERE report_period='2026Q3'").fetchone()[0])
print('Q3 distinct pairs',c.execute("SELECT count(*) FROM (SELECT DISTINCT fcode,bond_code FROM fund_holding_bond WHERE report_period='2026Q3')").fetchone()[0])
print('dup dist',[tuple(r) for r in c.execute("SELECT cnt,count(*) FROM (SELECT fcode,bond_code,count(*) cnt FROM fund_holding_bond WHERE report_period='2026Q3' GROUP BY 1,2) GROUP BY cnt ORDER BY cnt")])
print('extra rows',c.execute("SELECT count(*)-(SELECT count(*) FROM (SELECT DISTINCT fcode,bond_code FROM fund_holding_bond WHERE report_period='2026Q3')) FROM fund_holding_bond WHERE report_period='2026Q3'").fetchone()[0])
print('zqcc Q3 by observed',[tuple(r) for r in c.execute("SELECT substr(observed_at,1,10),count(*),count(DISTINCT code) FROM src_zqcc_holding WHERE report_period='2026Q3' GROUP BY 1 ORDER BY 1")])
print('zqcc Q3 rows',c.execute("SELECT count(*) FROM src_zqcc_holding WHERE report_period='2026Q3'").fetchone()[0])
print('zqcc distinct pairs',c.execute("SELECT count(*) FROM (SELECT DISTINCT code,bond_code FROM src_zqcc_holding WHERE report_period='2026Q3')").fetchone()[0])
print('--- funds losing rows ---')
q="""SELECT count(*) FROM (SELECT fcode,count(*) n FROM fund_holding_bond WHERE report_period='2026Q3' GROUP BY 1)"""
print('funds old',c.execute(q).fetchone()[0])
