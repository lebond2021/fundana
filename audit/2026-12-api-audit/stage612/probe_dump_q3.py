
import sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)
q="SELECT fcode,report_period,bond_code,coalesce(pct_nav,''),coalesce(bond_class,''),coalesce(market_value_wan,'') FROM fund_holding_bond WHERE report_period='2026Q3'"
for r in c.execute(q):
    print("\t".join(str(x) for x in r))
