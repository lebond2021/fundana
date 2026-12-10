
import sqlite3, json
from collections import Counter, defaultdict
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, args=()):
    return conn.execute(sql, args).fetchall()
run = "20261209T073753-screen-a6bbca"
ENH = {"bond_primary_enhanced","bond_secondary_enhanced","bond_convertible"}
rows = q("SELECT fcode, layer_reached, style_code, scores_json, passed FROM screen_decision WHERE run_id=?", (run,))
def qtl(a,p):
    a=sorted(a)
    if not a: return None
    k=(len(a)-1)*p; f=int(k); c=min(f+1,len(a)-1); return a[f]+(a[c]-a[f])*(k-f)
mom=[]; bystyle=defaultdict(list)
for r in rows:
    if r["layer_reached"] in ("L1","L2","L3","L5","L5.5"): continue
    if (r["style_code"] or "") in ENH: continue
    try: sc=json.loads(r["scores_json"] or "{}")
    except Exception: sc={}
    c=sc.get("composite")
    if c is None: continue
    mom.append(float(c)); bystyle[r["style_code"]].append(float(c))
print("dyn_mother n =", len(mom), " q70 raw =", round(qtl(mom,0.70),4), " q55 =", round(qtl(mom,0.55),4))
for s,v in sorted(bystyle.items(), key=lambda x:-len(x[1])):
    print("  style %-16s n=%4d q70raw=%8.4f q55raw=%8.4f" % (s, len(v), qtl(v,0.70), qtl(v,0.55)))

print("== screen_batch columns ==", [r[1] for r in q("PRAGMA table_info(screen_batch)")])
print("== screen_batch rows (latest 6) ==")
for r in q("SELECT * FROM screen_batch ORDER BY rowid DESC LIMIT 6"):
    print(dict(r))
print("== tables ==")
print([r[0] for r in q("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%lock%' OR name LIKE '%batch%'")])
