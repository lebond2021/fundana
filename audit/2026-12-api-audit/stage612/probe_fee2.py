
import sqlite3, json
from collections import Counter, defaultdict
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print("fee_tier cols:",[d[1] for d in c.execute("PRAGMA table_info(fund_fee_tier)")])
rows=[dict(r) for r in c.execute("SELECT fcode,kind,tier_no,days_lo,days_hi,rate_pct,fixed_cny,raw_label FROM fund_fee_tier WHERE kind='redemption'")]
print("redemption rows",len(rows),"funds",len({r['fcode'] for r in rows}))
byf=defaultdict(list)
for r in rows: byf[r['fcode']].append(r)
nodays=[f for f,v in byf.items() if all(r['days_lo'] is None and r['days_hi'] is None for r in v)]
print("funds with redemption rows but ALL tiers no day bounds:",len(nodays))
somedays=[f for f,v in byf.items() if any(r['days_lo'] is not None or r['days_hi'] is not None for r in v)]
print("funds with >=1 day-bounded tier:",len(somedays))
meta=set(r[0] for r in c.execute("SELECT DISTINCT fcode FROM fund_fee_meta"))
print("meta funds",len(meta))
print("meta but no redemption rows:",len(meta-set(byf)))
print("no redemption rows and no meta:", )
allfunds=set(r[0] for r in c.execute("SELECT DISTINCT fcode FROM fund"))
print("all funds",len(allfunds),"funds w/o any redemption row",len(allfunds-set(byf)))
# boundary probe
BOUND=[30,90,180,365,1095,1825]
def rate_at(v,d):
    cand=[r for r in v if (r['days_lo'] is None or d>=r['days_lo']) and (r['days_hi'] is None or d<=r['days_hi'])]
    if not cand: return None
    cand.sort(key=lambda r:(r['days_lo'] if r['days_lo'] is not None else -1))
    r=cand[-1]
    return r['rate_pct'] if r['rate_pct'] is not None else None
dist={d:Counter() for d in BOUND}
contra=[]
incomplete=0
for f,v in byf.items():
    vals=[rate_at(v,d) for d in BOUND]
    if sum(x is not None for x in vals)<2: incomplete+=1
    for d,x in zip(BOUND,vals):
        if x is not None: dist[d][x]+=1
    known=[(d,x) for d,x in zip(BOUND,vals) if x is not None]
    bad=[(a,b) for (a,x),(b,y) in zip(known,known[1:]) if y>x+1e-9]
    if bad: contra.append((f,bad,[(d,vals[i]) for i,d in enumerate(BOUND)]))
print("funds with <2 resolvable boundaries:",incomplete)
print("contradiction funds:",len(contra))
for f,bad,vals in contra[:12]: print(" ",f,bad,vals)
print("boundary value distributions:")
for d in BOUND:
    print(" ",d,dist[d].most_common(8))
# label stats
print("raw_label sample:",[tuple(r) for r in c.execute("SELECT raw_label,count(*) FROM fund_fee_tier WHERE kind='redemption' GROUP BY 1 ORDER BY 2 DESC LIMIT 6")])
