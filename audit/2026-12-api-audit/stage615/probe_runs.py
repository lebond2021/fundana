
import sqlite3, json
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
for r in conn.execute("SELECT run_id, status, started_at, finished_at, notes FROM run WHERE mode='daily' ORDER BY started_at DESC LIMIT 8"):
    print(r['run_id'], r['status'], r['started_at'], r['finished_at'])
    n = r['notes'] or ''
    print('   notes:', n[:400].replace(chr(10),' '))
