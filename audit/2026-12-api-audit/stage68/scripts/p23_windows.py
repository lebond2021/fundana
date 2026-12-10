
import sqlite3, json
from collections import Counter
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
def profile(run, limit=None):
    rows=q("SELECT metric_json FROM screen_run_input WHERE run_id=?",(run,))
    w=Counter(); pos=0; nn=0; n=0
    for r in rows:
        mj=json.loads(r["metric_json"] or "{}")
        w[tuple(sorted(mj.keys()))]+=1
        n+=1
        for k,v in mj.items():
            if isinstance(v,dict):
                if "positive_ratio_pct" in v: pos+=1; break
        for k,v in mj.items():
            if isinstance(v,dict) and "non_negative_ratio_pct" in v: nn+=1; break
    print(run, "rows",n, "windowsets", w.most_common(4), "with positive:",pos,"with non_negative:",nn)
for run in ("20261209T073753-screen-a6bbca","20261209T213912-screen-4f437f","20261204T213226-screen-238bb0","20261208T230542-screen-8d1097"):
    profile(run)
