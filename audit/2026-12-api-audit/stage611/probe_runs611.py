
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); c.row_factory = sqlite3.Row
for r in c.execute("SELECT run_id, mode, started_at, finished_at, status, notes FROM run WHERE started_at >= '2026-12-10T20:00' ORDER BY started_at"):
    print(dict(r))
print('--- publications')
for r in c.execute("SELECT generation, publication_id, created_at, nav_as_of, metric_as_of, status, supersedes_publication_id, revision_reason FROM publication ORDER BY generation DESC LIMIT 4"):
    print(dict(r))
