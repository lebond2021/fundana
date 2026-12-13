
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
print('run_stage cols',[r['name'] for r in c.execute("PRAGMA table_info(run_stage)")])
for r in q("""SELECT * FROM run_stage WHERE started_at>='2026-12-12T12:00' ORDER BY started_at"""):
    d=dict(r)
    print(' ',d.get('run_id'),d.get('stage'),d.get('started_at'),json.dumps({k:v for k,v in d.items() if k not in ('run_id','stage','started_at')},ensure_ascii=False)[:300])
