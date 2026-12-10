
import sqlite3, json
from collections import defaultdict
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, args=()):
    return conn.execute(sql, args).fetchall()
run = "20261209T073753-screen-a6bbca"
rows = q("SELECT fcode, layer_reached, style_code, scores_json, passed FROM screen_decision WHERE run_id=?", (run,))
def qtl(a,p):
    a=sorted(a)
    if not a: return None
    k=(len(a)-1)*p; f=int(k); c=min(f+1,len(a)-1); return a[f]+(a[c]-a[f])*(k-f)
def wins(a, lo=0.05, hi=0.95):
    s=sorted(a); L=qtl(s,lo); H=qtl(s,hi)
    return [min(max(v,L),H) for v in s]
ENH={"bond_primary_enhanced","bond_secondary_enhanced","bond_convertible"}
sets = {}
allsurv=[]; mother=[]; enhanced=[]
for r in rows:
    try: sc=json.loads(r["scores_json"] or "{}")
    except Exception: sc={}
    c=sc.get("composite")
    if c is None: continue
    if r["layer_reached"] in ("L1","L2","L3","L5","L5.5"): continue
    allsurv.append(float(c))
    if (r["style_code"] or "") in ENH: enhanced.append(float(c))
    else: mother.append(float(c))
print("n survivors", len(allsurv), "mother", len(mother), "enh", len(enhanced))
print("all q70", round(qtl(allsurv,.7),4), "wins", round(qtl(wins(allsurv),.7),4))
print("mother q70", round(qtl(mother,.7),4), "wins", round(qtl(wins(mother),.7),4))
# L1-excluded alternative: include all decisions with composite (incl. failures at L2/L3/L5?)
allc=[]
for r in rows:
    try: sc=json.loads(r["scores_json"] or "{}")
    except Exception: sc={}
    if sc.get("composite") is not None: allc.append(float(sc["composite"]))
print("all decisions with composite", len(allc), "q70", round(qtl(allc,.7),4), "wins", round(qtl(wins(allc),.7),4))
print("== research pool? ==")
print([r[1] for r in q("PRAGMA table_info(screen_research_pool)")])
