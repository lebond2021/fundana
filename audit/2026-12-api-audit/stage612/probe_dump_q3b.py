
import sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)
print("holding cols:",[d[1] for d in c.execute("PRAGMA table_info(fund_holding_bond)")])
print("src cols:",[d[1] for d in c.execute("PRAGMA table_info(src_zqcc_holding)")])
q="""SELECT h.fcode,h.report_period,h.bond_code,coalesce(h.pct_nav,''),coalesce(h.bond_class,''),
 coalesce(h.market_value_wan,''),coalesce((SELECT max(observed_at) FROM src_zqcc_holding s
 WHERE s.code=h.fcode AND s.bond_code=h.bond_code AND s.report_period=h.report_period),'') 
 FROM fund_holding_bond h WHERE h.report_period IN ('2026Q3','2026Q2')"""
for r in c.execute(q):
    print("\t".join(str(x) for x in r))
