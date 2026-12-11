
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
RUN = "20261211T073802-screen-2e8975"
d = json.loads(c.execute("SELECT board_trim_json FROM screen_run WHERE run_id=?", (RUN,)).fetchone()[0])
for k in d: print(k, "boards=", d[k].get("boards"), "n=", d[k].get("n"), "examples_n=", len(d[k].get("examples", [])))
ENH = {"bond_primary_enhanced","bond_secondary_enhanced","bond_convertible"}
print("--- family_rep_lost examples style ---")
for f in d["family_rep_lost"]["examples"]:
    r = c.execute("SELECT layer_reached,style_code FROM screen_decision WHERE run_id=? AND fcode=?", (RUN,f)).fetchone()
    print(f, r["layer_reached"] if r else None, r["style_code"] if r else None, "ENH" if r and r["style_code"] in ENH else "")
print("--- enhanced L9 pool order (16) ---")
rows=[dict(r) for r in c.execute("SELECT fcode,style_code,scores_json FROM screen_decision WHERE run_id=? AND layer_reached='L9'",(RUN,))]
def sc(r,k):
    try: return float(json.loads(r["scores_json"] or "{}").get(k) or 0)
    except: return 0.0
rows.sort(key=lambda r:(-sc(r,"rank_score"),-sc(r,"formal_score"),-sc(r,"composite"),r["fcode"]))
ep=[r for r in rows if r["style_code"] in ENH]
pub={x[0] for x in c.execute("SELECT fcode FROM screen_pick WHERE run_id=? AND board='bond_enhanced'",(RUN,))}
for i,r in enumerate(ep): print(i, r["fcode"], r["style_code"], "PUB" if r["fcode"] in pub else "")
