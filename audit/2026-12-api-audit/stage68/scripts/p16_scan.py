
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
def qtl(a,p):
    a=sorted(a)
    if not a: return None
    k=(len(a)-1)*p; f=int(k); c=min(f+1,len(a)-1); return a[f]+(a[c]-a[f])*(k-f)
ENH={"bond_primary_enhanced","bond_secondary_enhanced","bond_convertible"}
runs=[r[0] for r in q("SELECT DISTINCT run_id FROM screen_decision ORDER BY run_id DESC")]
print("total runs with decisions:", len(runs))
best=[]
for run in runs:
    rows=q("SELECT layer_reached, style_code, scores_json FROM screen_decision WHERE run_id=?",(run,))
    mom=[]
    for r in rows:
        if r["layer_reached"] in ("L1","L2","L3","L5","L5.5"): continue
        if (r["style_code"] or "") in ENH: continue
        try: sc=json.loads(r["scores_json"] or "{}")
        except Exception: sc={}
        if sc.get("composite") is not None: mom.append(float(sc["composite"]))
    if len(mom)<50: continue
    v=qtl(mom,0.7)
    best.append((abs(v-55.3053), run, len(mom), round(v,4)))
best.sort()
for b in best[:8]: print(b)
