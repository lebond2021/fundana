
import json,sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
cols=[d[1] for d in c.execute("PRAGMA table_info(screen_run)")]
print("cols:",cols)
r=c.execute("SELECT * FROM screen_run WHERE run_id=?",("20261211T073802-screen-2e8975",)).fetchone()
d=dict(r)
for k,v in d.items():
    if k in ("board_trim_json",):
        t=json.loads(v or "{}")
        print(k,"keys:",list(t.keys()))
        print(json.dumps(t,ensure_ascii=False)[:2500])
    elif isinstance(v,str) and len(v)>300:
        print(k,"=",v[:200],"...")
    else:
        print(k,"=",v)
