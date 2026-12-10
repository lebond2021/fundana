
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
r = dict(c.execute("SELECT * FROM run WHERE run_id='20261210T213001-daily-d4c52e'").fetchone())
print(r["started_at"], r["finished_at"], r["status"])
print(json.dumps(json.loads(r["notes"]), ensure_ascii=False, indent=1)[:3000])
