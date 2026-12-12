
import sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c=conn.cursor()
import sys
sys.path.insert(0,'/app')
from fundana import risk_gate, db as dbm
print('today_cn', dbm.today_cn())
for f in ('472007','010983','019500'):
    per = risk_gate.latest_disclosed_period(conn, f, dbm.today_cn())
    print('---', f, 'disclosed period:', per)
    for r in c.execute("SELECT bond_class, COUNT(*) n, ROUND(SUM(pct_nav),4) s FROM fund_holding_bond WHERE fcode=? AND report_period=? GROUP BY 1 ORDER BY s DESC",(f,per)):
        print('   ', dict(r))
    tot=c.execute("SELECT ROUND(SUM(pct_nav),4), COUNT(*) FROM fund_holding_bond WHERE fcode=? AND report_period=?",(f,per)).fetchone()
    print('    total', tot[0], 'rows', tot[1])
    allsum=c.execute("SELECT ROUND(SUM(pct_nav),2) FROM fund_holding_bond WHERE fcode=?",(f,)).fetchone()[0]
    print('    ALL-PERIOD SUM (old bug value):', allsum)
