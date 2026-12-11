import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); c.row_factory = sqlite3.Row
for r in c.execute("SELECT run_id, mode, status, started_at, finished_at, heartbeat_at, substr(coalesce(notes,''),1,260) AS n FROM run WHERE started_at >= '2026-12-10T23:00' ORDER BY started_at"):
    print(r['started_at'], r['mode'], r['status'], r['run_id'])
    print('   notes:', (r['n'] or '').replace(chr(10),' '))
print('--- publication ---')
for r in c.execute("SELECT * FROM publication ORDER BY created_at DESC LIMIT 5"):
    d = dict(r)
    print({k: d[k] for k in d if k in ('generation','publication_id','nav_as_of','metric_as_of','created_at','run_id','context_id')})
