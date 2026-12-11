
import sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)
for r in c.execute("SELECT fcode,report_period,bond_code,coalesce(pct_nav,-1) FROM fund_holding_bond WHERE report_period IN ('2026Q2','2026Q3') ORDER BY 1,2,3"):
    print('%s\t%s\t%s\t%.6f'%r)
