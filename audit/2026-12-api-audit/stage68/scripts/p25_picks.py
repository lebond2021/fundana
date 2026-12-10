
import sqlite3, json, os
from collections import Counter
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
cur="20261209T073753-screen-a6bbca"
print("== screen_pick cols ==", [c[1] for c in q("PRAGMA table_info(screen_pick)")])
print("== pick sample ==")
for x in q("SELECT * FROM screen_pick WHERE run_id=? AND board=? LIMIT 1",(cur,"bond_core")):
    print({k:(str(x[k])[:300]) for k in x.keys()})
for layer in ("L6E","L1","L2","L3","L5","L5.5"):
    c=Counter()
    for x in q("SELECT reason_codes_json FROM screen_decision WHERE run_id=? AND layer_reached=?",(cur,layer)):
        for rs in json.loads(x["reason_codes_json"] or "[]"):
            c[rs]+=1
    print("==",layer,"n=",sum(1 for _ in q("SELECT 1 FROM screen_decision WHERE run_id=? AND layer_reached=?",(cur,layer))), c.most_common(6))
d="/app/reports/screen/"+cur
print("== files ==", sorted(os.listdir(d)) if os.path.isdir(d) else "missing")
for f in ("board_trim.json","board_diff.json","board_meta.json"):
    p=os.path.join(d,f)
    if os.path.exists(p):
        j=json.load(open(p))
        print("==",f,"keys:",list(j)[:20] if isinstance(j,dict) else type(j))
        s=json.dumps(j,ensure_ascii=False)
        print(s[:2500])
