
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print([r[1] for r in c.execute("PRAGMA table_info(run_context)")])
print([r[1] for r in c.execute("PRAGMA table_info(universe_scope_v2)")][:40])
rows=c.execute("SELECT * FROM run_context ORDER BY rowid DESC LIMIT 3").fetchall()
for r in rows:
    d=dict(r)
    for k in list(d):
        if isinstance(d[k],str) and len(d[k])>200: d[k]=d[k][:120]+'...'
    print(json.dumps(d,ensure_ascii=False)[:1500])
