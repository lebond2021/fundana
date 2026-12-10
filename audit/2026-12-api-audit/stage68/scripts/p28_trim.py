
import sqlite3, json
from collections import Counter, defaultdict
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
print("screen_run cols:", [c[1] for c in q("PRAGMA table_info(screen_run)")])
cur="20261209T073753-screen-a6bbca"
for x in q("SELECT * FROM screen_run WHERE run_id=?",(cur,)):
    for k in x.keys():
        v=str(x[k])
        if v and v!="None" and (k.endswith("_json") or "trim" in k or "board" in k):
            print(k, "=>", v[:300])
