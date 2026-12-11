
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
RUN="20261211T073802-screen-2e8975"
dec={}
for r in c.execute("SELECT fcode,style_code,passed,layer_reached,scores_json,reason_codes_json FROM screen_decision WHERE run_id=?",(RUN,)):
    sc=json.loads(r["scores_json"] or "{}")
    dec[r["fcode"]]=dict(style=r["style_code"],layer=r["layer_reached"],sc=sc,
                         reasons=json.loads(r["reason_codes_json"] or "[]"))
picks={}
for r in c.execute("SELECT board,rank,fcode,formal_score,rank_score FROM screen_pick WHERE run_id=? ORDER BY board,rank",(RUN,)):
    picks.setdefault(r["board"],[]).append(dict(r))
print("L9 styles:", sorted({(d["style"],) for d in dec.values() if d["layer"]=="L9"}))
from collections import Counter
print("L9 by style:",Counter(d["style"] for d in dec.values() if d["layer"]=="L9"))
for b in ("bond_stable","bond_enhanced","bond_watch","bond_locked"):
    print(b,"styles:",Counter(dec[p["fcode"]]["style"] for p in picks.get(b,[]) if p["fcode"] in dec))
def key(f):
    sc=dec[f]["sc"] or {}
    return (-(sc.get("rank_score") or 0.0), -float(sc.get("formal_score") or 0.0), -(sc.get("composite") or 0.0), f)
l9=[f for f,d in dec.items() if d["layer"]=="L9"]
enh_styles={s for s in {d["style"] for d in dec.values() if d["layer"]=="L9"} if "enh" in (s or "") or "conv" in (s or "")}
print("enh_styles guess:",enh_styles)
stable_pool=sorted([f for f in l9 if dec[f]["style"] not in enh_styles], key=key)
enh_pool=sorted([f for f in l9 if dec[f]["style"] in enh_styles], key=key)
print("pool sizes stable/enh:",len(stable_pool),len(enh_pool))
pub_s=[p["fcode"] for p in picks["bond_stable"]]
pub_e=[p["fcode"] for p in picks["bond_enhanced"]]
print("top33 stable == published?", stable_pool[:33]==pub_s)
print("first mismatch idx:", next((i for i,(a,b) in enumerate(zip(stable_pool,pub_s)) if a!=b), None))
print("enh top11 == published?", enh_pool[:11]==pub_e)
print("published stable in pool idx:", [stable_pool.index(f) if f in stable_pool else -1 for f in pub_s][:40])
