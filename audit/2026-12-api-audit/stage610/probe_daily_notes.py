import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, *a: c.execute(s, a).fetchall()
out = {}
for row in q("SELECT run_id, mode, status, started_at, finished_at, notes FROM run ORDER BY started_at DESC LIMIT 6"):
    d = dict(row)
    try: d['notes'] = json.loads(d['notes'])
    except Exception: d['notes'] = str(d['notes'])[:400]
    out.setdefault('runs', []).append(d)
print(json.dumps(out, ensure_ascii=False, default=str, indent=1)[:6000])