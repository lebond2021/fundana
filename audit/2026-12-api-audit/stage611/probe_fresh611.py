
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); c.row_factory = sqlite3.Row
row = c.execute('SELECT * FROM screen_run ORDER BY created_at DESC LIMIT 1').fetchone()
print({k: (str(row[k])[:60] if k in ('board_trim_json','freshness_json') else row[k]) for k in row.keys()})
fj = json.loads(row['freshness_json'] or '{}')
print('fresh keys', list(fj)[:20])
print(json.dumps(fj, ensure_ascii=False)[:900])
n = c.execute("SELECT notes FROM run WHERE run_id=?", (row['run_id'],)).fetchone()
print('notes', (n[0] if n else None) and str(n[0])[:600])
