
import sqlite3, json
from collections import Counter, defaultdict
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
run="20261209T073753-screen-a6bbca"
picks=q("SELECT board, fcode FROM screen_pick WHERE run_id=?",(run,))
styles={r["fcode"]:r["style_code"] for r in q("SELECT fcode, style_code FROM fund_style")}
d=defaultdict(Counter)
for p in picks: d[p["board"]][styles.get(p["fcode"],"unknown")]+=1
for b in sorted(d): print(b, dict(d[b]))
print("== type/scale of members (fund_profile) ==")
