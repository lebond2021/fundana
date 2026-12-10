
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
def qtl(a,p):
    a=sorted(a)
    if not a: return None
    k=(len(a)-1)*p; f=int(k); c=min(f+1,len(a)-1); return a[f]+(a[c]-a[f])*(k-f)
ENH={"bond_primary_enhanced","bond_secondary_enhanced","bond_convertible"}
for run in ("20261209T213912-screen-4f437f","20261209T073753-screen-a6bbca","20261208T230542-screen-8d1097","20261204T213226-screen-238bb0"):
    try:
        rows=q("SELECT layer_reached, style_code, scores_json FROM screen_decision WHERE run_id=?",(run,))
    except Exception as e:
        print(run,"ERR",e); continue
    mom=[]
    for r in rows:
        if r["layer_reached"] in ("L1","L2","L3","L5","L5.5"): continue
        if (r["style_code"] or "") in ENH: continue
        try: sc=json.loads(r["scores_json"] or "{}")
        except Exception: sc={}
        if sc.get("composite") is not None: mom.append(float(sc["composite"]))
    if len(mom)<10: print(run,"n too small",len(mom)); continue
    print(run, "n=",len(mom), "q70=", round(qtl(mom,0.7),4), "q55=",round(qtl(mom,0.55),4))
