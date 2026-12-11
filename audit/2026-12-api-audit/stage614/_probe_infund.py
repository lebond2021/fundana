
import sqlite3, json
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
funds={r[0] for r in cur.execute("SELECT fcode FROM fund")}
def resolvable(tiers,h):
    best=None
    for lo,hi,rate in tiers:
        if rate is None: continue
        if lo is None and hi is None: continue
        lo_f=float(lo or 0); hi_f=float(hi) if hi is not None else float("inf")
        if lo_f<=h<=hi_f:
            if best is None or lo_f>=best[0]: best=(lo_f,float(rate))
    return None if best is None else best[1]
red={}
for r in cur.execute("SELECT fcode,days_lo,days_hi,rate_pct FROM fund_fee_tier WHERE kind='redemption'"):
    red.setdefault(r["fcode"],[]).append((r["days_lo"],r["days_hi"],r["rate_pct"]))
rec=[r[0] for r in cur.execute("SELECT fcode FROM fund_profile WHERE recurring_fee_pct IS NOT NULL")]
rec_in=[f for f in rec if f in funds]
H=(30,90,180,365,1095,1825)
six=[f for f in rec_in if all(resolvable(red.get(f,[]),h) is not None for h in H)]
five=[f for f in rec_in if all(resolvable(red.get(f,[]),h) is not None for h in H[1:])]
day=[f for f in red if f in funds and any((lo is not None or hi is not None) for lo,hi,_ in red[f])]
noday=[f for f in red if f in funds and not any((lo is not None or hi is not None) for lo,hi,_ in red[f])]
nored=[f for f in funds if f not in red]
print(json.dumps({"rec_in":len(rec_in),"six":len(six),"six_pct":round(100*len(six)/len(rec_in),4),
 "five":len(five),"five_pct":round(100*len(five)/len(rec_in),4),
 "day_in":len(day),"noday_in":len(noday),"red_in":len([f for f in red if f in funds]),
 "nored_in":len(nored),"noday_over_red_in_pct":round(100*len(noday)/len([f for f in red if f in funds]),4),
 "six_over_red_in":len([f for f in six if f in red])},ensure_ascii=True,indent=1))
