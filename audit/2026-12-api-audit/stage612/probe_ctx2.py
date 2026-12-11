
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print('run_context rows', c.execute("SELECT count(*) FROM run_context").fetchone()[0])
print('screen_run cols', [r[1] for r in c.execute("PRAGMA table_info(screen_run)")])
r=c.execute("SELECT * FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()
d=dict(r)
for k in list(d):
    if isinstance(d[k],str) and len(d[k])>400: d[k]=d[k][:200]+'...(%d)'%len(d[k])
print(json.dumps(d,ensure_ascii=False)[:2000])
