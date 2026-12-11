
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
r=c.execute("SELECT freshness_json,context_id FROM screen_run WHERE run_id='20261211T073802-screen-2e8975'").fetchone()
print(json.dumps(json.loads(r['freshness_json']),ensure_ascii=False,indent=1))
print('tables with context:', [t[0] for t in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%context%'")])
print('pub cols', [x[1] for x in c.execute("PRAGMA table_info(publication)")])
p=c.execute("SELECT * FROM publication ORDER BY created_at DESC LIMIT 2").fetchall()
for row in p:
    d=dict(row)
    for k in list(d):
        if isinstance(d[k],str) and len(d[k])>300: d[k]=d[k][:200]+'...(%d)'%len(d[k])
    print(json.dumps(d,ensure_ascii=False)[:1200])
