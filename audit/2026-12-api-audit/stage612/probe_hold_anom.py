
import sqlite3, json, statistics as st
from collections import defaultdict
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
rows=[dict(r) for r in c.execute("SELECT fcode,report_period,bond_code,bond_name,pct_nav,market_value_wan FROM fund_holding_bond WHERE report_period='2026Q3' AND pct_nav IS NOT NULL AND pct_nav>0 AND market_value_wan IS NOT NULL")]
print("rows",len(rows))
byf=defaultdict(list)
for r in rows: byf[r['fcode']].append(r)
out=[]
for f,v in byf.items():
    imps=[(r['market_value_wan']/r['pct_nav']*100) for r in v]
    med=st.median(imps)
    if med<=0: continue
    for r,imp in zip(v,imps):
        ratio=imp/med
        if ratio>2: out.append(dict(fcode=f,period=r['report_period'],bond_code=r['bond_code'],pct_nav=r['pct_nav'],implied_nav=round(imp,4),median_implied=round(med,4),ratio=round(ratio,3)))
print("ratio>2 rows:",len(out),"funds:",len({o['fcode'] for o in out}))
out.sort(key=lambda x:-x['ratio'])
for o in out[:15]: print(" ",o)
print("ratio dist:",{k:sum(1 for o in out if o['ratio']>k) for k in (2,3,5,10,50,100)})
# real nav ratio
nav={}
for r in c.execute("SELECT fcode,nav_date,unit_nav FROM fund_nav_daily WHERE nav_date='2026-09-30'"):
    nav[r['fcode']]=r['unit_nav']
print("nav rows on 09-30:",len(nav))
rr=[]
for o in out:
    n=nav.get(o['fcode'])
    if n: rr.append((o['fcode'],o['ratio'],round(o['implied_nav']/n,3),n))
print("with real nav:",len(rr),"top:",sorted(rr,key=lambda x:-x[2])[:10])
# weight>100%
w=[dict(r) for r in c.execute("SELECT fcode,report_period,bond_code,bond_name,pct_nav,market_value_wan FROM fund_holding_bond WHERE pct_nav>100 ORDER BY pct_nav DESC")]
print("pct_nav>100 rows:",len(w))
for r in w[:10]: print(" ",r)
