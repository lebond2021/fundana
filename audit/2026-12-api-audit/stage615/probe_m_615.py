import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
rows = [dict(r) for r in c.execute("SELECT lifecycle_state, availability_state, disclosure_state, COUNT(*) n FROM fund_lifecycle_state GROUP BY 1,2,3 ORDER BY 4 DESC")]
tot = c.execute('SELECT COUNT(*) FROM fund_lifecycle_state').fetchone()[0]
print(json.dumps({'total': tot, 'rows': rows}, ensure_ascii=False))