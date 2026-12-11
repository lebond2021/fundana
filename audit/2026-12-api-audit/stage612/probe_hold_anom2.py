
import sqlite3, statistics as st
from collections import defaultdict, Counter
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
rows=[dict(r) for r in c.execute("SELECT fcode,report_period,bond_code,pct_nav,market_value_wan FROM fund_holding_bond WHERE pct_nav IS NOT NULL AND pct_nav>0 AND market_value_wan IS NOT NULL")]
print("rows",len(rows))
byfp=defaultdict(list)
for r in rows: byfp[(r['fcode'],r['report_period'])].append(r)
out=[]
for (f,p),v in byfp.items():
    imps=[r['market_value_wan']/r['pct_nav']*100 for r in v]
    med=st.median(imps)
    if med<=0: continue
    for r,imp in zip(v,imps):
        if imp/med>2: out.append((f,p,r['bond_code'],round(r['pct_nav'],4),round(imp,3),round(med,3),round(imp/med,2)))
print("ratio>2 rows:",len(out),"fund-periods:",len({(o[0],o[1]) for o in out}))
print("by period:",Counter(o[1] for o in out).most_common(10))
for o in sorted(out,key=lambda x:-x[6])[:12]: print("  ",o)
print("pct_nav>100 by period:",Counter(r['report_period'] for r in rows if r['pct_nav']>100).most_common(8))
print("pct_nav>100 Q3 rows:",[ (r['fcode'],r['bond_code'],round(r['pct_nav'],2),r['market_value_wan']) for r in rows if r['pct_nav']>100 and r['report_period']=='2026Q3'][:8])
