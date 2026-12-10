
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); c.row_factory = sqlite3.Row
out = {}
out['pub_cols'] = [r[1] for r in c.execute("PRAGMA table_info(publication)")]
out['running'] = [dict(r) for r in c.execute("SELECT run_id,mode,status,started_at FROM run WHERE finished_at IS NULL OR status IN ('running','started') ORDER BY started_at DESC LIMIT 10")]
out['recent'] = [dict(r) for r in c.execute("SELECT run_id,mode,status,started_at,finished_at,notes FROM run ORDER BY started_at DESC LIMIT 5")]
print(json.dumps(out, ensure_ascii=False, indent=1))
