
import sqlite3, json
from collections import Counter
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
print("== tables ==", [r[0] for r in q("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")])
print("== screen_decision cols ==", [c[1] for c in q("PRAGMA table_info(screen_decision)")])
cur="20261209T073753-screen-a6bbca"
r=q("SELECT * FROM screen_decision WHERE run_id=? LIMIT 2",(cur,))
for x in r: print({k:(str(x[k])[:200]) for k in x.keys()})
print("== L6E reason top ==")
c=Counter()
for x in q("SELECT reasons_json FROM screen_decision WHERE run_id=? AND layer='L6E'",(cur,)):
    for rs in (json.loads(x["reasons_json"] or "[]") or []):
        c[rs.split(":")[0] if isinstance(rs,str) else str(rs)]+=1
print(c.most_common(12))
print("== L9 sample row ==")
for x in q("SELECT * FROM screen_decision WHERE run_id=? AND layer='L9' LIMIT 1",(cur,)):
    print({k:(str(x[k])[:400]) for k in x.keys()})
