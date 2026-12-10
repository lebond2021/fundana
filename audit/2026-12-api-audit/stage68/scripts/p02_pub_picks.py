
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, args=()):
    return conn.execute(sql, args).fetchall()

print("== publication (last 6) ==")
for r in q("SELECT * FROM publication ORDER BY generation DESC LIMIT 6"):
    d=dict(r)
    for k in list(d):
        if isinstance(d[k],str) and len(d[k])>300: d[k]=d[k][:300]+"..."
    print(json.dumps(d, ensure_ascii=False, default=str))

for run in ("20261209T073753-screen-a6bbca","20261209T213912-screen-4f437f","20261208T230542-screen-8d1097"):
    print("== screen_pick counts", run, "==")
    for r in q("SELECT board, COUNT(*) n, MIN(rank) mn, MAX(rank) mx FROM screen_pick WHERE run_id=? GROUP BY board ORDER BY board", (run,)):
        print(dict(r))

print("== screen_batch (last 8) ==")
for r in q("SELECT * FROM screen_batch ORDER BY frozen_at DESC LIMIT 8"):
    d=dict(r)
    for k in list(d):
        if isinstance(d[k],str) and len(d[k])>200: d[k]=d[k][:200]+"..."
    print(json.dumps(d, ensure_ascii=False, default=str))
