import sqlite3, json, sys
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
rows = cur.execute("SELECT name, type, sql FROM sqlite_master WHERE type IN ('table','view') ORDER BY name").fetchall()
out = []
for r in rows:
    n = r['name']
    try:
        cnt = cur.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0]
    except Exception as e:
        cnt = f'ERR:{e}'
    out.append({'name': n, 'type': r['type'], 'rows': cnt, 'sql': (r['sql'] or '')[:400]})
print(json.dumps(out, ensure_ascii=False, indent=1))
