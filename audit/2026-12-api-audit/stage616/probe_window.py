
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
rows=[dict(r) for r in c.execute("SELECT run_id, mode, started_at, finished_at, status, notes FROM run WHERE started_at >= '2026-12-12T20' ORDER BY started_at")]
print(json.dumps(rows, ensure_ascii=False, indent=1)[:4000])
print('--- latest publication')
for r in c.execute("SELECT publication_id, generation, created_at, nav_as_of, coverage_pct, coverage_qualified FROM publication ORDER BY generation DESC LIMIT 3"):
    print(dict(r))
print('--- scheduler heartbeat')
try:
    for r in c.execute("SELECT key, value, updated_at FROM app_state WHERE key LIKE '%sched%'"):
        print(dict(r))
except Exception as e:
    print('app_state err', e)
