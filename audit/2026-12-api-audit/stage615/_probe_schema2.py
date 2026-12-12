
import sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
for t in ('fund','fund_nav_daily','fund_share_class','fund_lifecycle_state','fetch_log','raw_object','run_stage','screen_run_input','fund_profile','source_state'):
    print('==',t)
    print('  ', [r[1] for r in c.execute("PRAGMA table_info(%s)"%t)])
print('--- fund_nav_daily date_evidence values (2026-12-11) ---')
for r in c.execute("SELECT date_evidence, COUNT(*) n FROM fund_nav_daily WHERE nav_date='2026-12-11' GROUP BY 1 ORDER BY 2 DESC"):
    print(dict(r))
print('--- fund_nav_daily rows on 2026-12-11 total:', c.execute("SELECT COUNT(*) FROM fund_nav_daily WHERE nav_date='2026-12-11'").fetchone()[0])
print('--- fund_lifecycle_state sample ---')
for r in c.execute("SELECT * FROM fund_lifecycle_state LIMIT 3"):
    print(dict(r))
print('--- nav_gap_queue for context ---')
for r in c.execute("SELECT schedule_class, gap_state, COUNT(*) n, SUM(attempts) att FROM nav_gap_queue WHERE context_id='9e1bf771e70f5d8d77fdee306db2986c' GROUP BY 1,2"):
    print(dict(r))
print('--- nav_gap_queue overall gap_date 2026-12-11 ---')
for r in c.execute("SELECT gap_state, schedule_class, COUNT(*) n FROM nav_gap_queue WHERE gap_date='2026-12-11' GROUP BY 1,2 ORDER BY 3 DESC"):
    print(dict(r))
