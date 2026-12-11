
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print('pub cols', [x[1] for x in c.execute("PRAGMA table_info(publication)")])
for row in c.execute("SELECT * FROM publication ORDER BY created_at DESC LIMIT 2"):
    d=dict(row)
    for k in list(d):
        if isinstance(d[k],str) and len(d[k])>260: d[k]=d[k][:200]+'...(%d)'%len(d[k])
    print(json.dumps(d,ensure_ascii=False)[:1400]); print('---')
