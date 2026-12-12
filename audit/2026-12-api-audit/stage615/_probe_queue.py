
import sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
print('nav_gap_queue total:', c.execute("SELECT COUNT(*) FROM nav_gap_queue").fetchone()[0])
for r in c.execute("SELECT gap_date, COUNT(*) n FROM nav_gap_queue GROUP BY 1 ORDER BY 1 DESC LIMIT 12"):
    print(dict(r))
print('-- gap_state mix (all) --')
for r in c.execute("SELECT gap_state, COUNT(*) n FROM nav_gap_queue GROUP BY 1"):
    print(dict(r))
print('-- context_id distinct --')
for r in c.execute("SELECT context_id, COUNT(*) n FROM nav_gap_queue GROUP BY 1 ORDER BY 2 DESC LIMIT 5"):
    print(dict(r))
print('-- run_stage for failed daily --')
for r in c.execute("SELECT seq, stage, status, recorded_at, substr(detail_json,1,300) d FROM run_stage WHERE run_id='20261211T213000-daily-4351d5' ORDER BY seq"):
    print(dict(r))
