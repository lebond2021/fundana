
import sqlite3, json
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
print('-- fetch_log by source/status for failed daily --')
for r in c.execute("SELECT source_id, status, COUNT(*) n, SUM(CASE WHEN business_ok=1 THEN 1 ELSE 0 END) ok FROM fetch_log WHERE run_id='20261211T213000-daily-4351d5' GROUP BY 1,2 ORDER BY 3 DESC LIMIT 30"):
    print(dict(r))
print('-- sample fetch_log rows --')
for r in c.execute("SELECT * FROM fetch_log WHERE run_id='20261211T213000-daily-4351d5' LIMIT 4"):
    d=dict(r); print({k:(str(d[k])[:80] if d[k] is not None else None) for k in d})
print('-- nav_gap_queue sample --')
for r in c.execute("SELECT * FROM nav_gap_queue ORDER BY gap_date DESC LIMIT 5"):
    print(dict(r))
print('-- runs after 21:33 on 12-11/12-12 --')
for r in c.execute("SELECT run_id, mode, started_at, status, notes FROM run WHERE started_at>='2026-12-11T21:33:00' ORDER BY started_at"):
    print(dict(r))
