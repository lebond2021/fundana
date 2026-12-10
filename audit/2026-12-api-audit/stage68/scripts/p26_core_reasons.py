
import sqlite3, json
from collections import Counter, defaultdict
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
cur="20261209T073753-screen-a6bbca"
picks=defaultdict(set)
for x in q("SELECT board,fcode FROM screen_pick WHERE run_id=?",(cur,)):
    picks[x["board"]].add(x["fcode"])
rows=q("SELECT fcode, style_code, scores_json, data_flags_json, thresholds_json, risk_json FROM screen_decision WHERE run_id=? AND layer_reached='L9'",(cur,))
print("L9 n=",len(rows))
reason=Counter(); det=[]
for x in rows:
    df=json.loads(x["data_flags_json"] or "{}")
    sc=json.loads(x["scores_json"] or "{}")
    st=x["style_code"] or "?"
    core = x["fcode"] in picks["bond_core"]
    share = df.get("share_scale") or df.get("share_scale_yi")
    det.append((x["fcode"], st, share, sc.get("coverage",{}).get("is_full_3y"), sc.get("rank_score"), core))
print("sample:", det[:3])
# aggregate: not in core
nc=[d for d in det if not d[5]]
print("not in core:",len(nc))
print("styles of non-core:",Counter(d[1] for d in nc))
print("styles of core:",Counter(d[1] for d in det if d[5]))
print("non-core share_scale None:",sum(1 for d in nc if d[2] is None))
vals=[d[2] for d in nc if isinstance(d[2],(int,float))]
print("non-core share<2:",sum(1 for v in vals if v<2),"of",len(vals),"min",min(vals) if vals else None,"max",max(vals) if vals else None)
vals2=[d[2] for d in det if d[5] and isinstance(d[2],(int,float))]
print("core share<2:",sum(1 for v in vals2 if v<2),"of",len(vals2))
print("non-core is_full_3y false:",sum(1 for d in nc if d[3] is not True))
print("L9 styles:",Counter(d[1] for d in det))
