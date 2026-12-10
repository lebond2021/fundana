import sqlite3,sys
c=sqlite3.connect("file:"+sys.argv[1]+"?mode=ro",uri=True); c.row_factory=sqlite3.Row
for r in c.execute("SELECT run_id,mode,status,started_at,finished_at,notes FROM run WHERE mode='daily' ORDER BY started_at DESC LIMIT 3"):
    print(dict(r))
r=c.execute("SELECT run_id,status,notes FROM run ORDER BY started_at DESC LIMIT 1").fetchone(); print("last",dict(r))
print("ctx", [dict(x) for x in c.execute("SELECT business_date,nav_as_of,metric_as_of,universe_size,covered_on_as_of FROM run_context_v2 ORDER BY created_at DESC LIMIT 2")])
