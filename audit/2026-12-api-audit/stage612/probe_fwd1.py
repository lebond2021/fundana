
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print('--- screen_pick boards for gen100 run ---')
for r in c.execute("SELECT board,count(*),min(rank),max(rank) FROM screen_pick WHERE run_id='20261211T073802-screen-2e8975' GROUP BY 1 ORDER BY 2 DESC"):
    print(tuple(r))
print('--- board_diff_path ---')
r=c.execute("SELECT board_diff_path,board_trim_json,ranking_profile,profile FROM screen_run WHERE run_id='20261211T073802-screen-2e8975'").fetchone()
print(dict(r))
print('--- forward cohorts ---')
for r in c.execute("SELECT cohort_id,run_id,publication_id,business_date,source,universe_count,investable_count,is_revision,revision_of,created_at FROM forward_cohort ORDER BY business_date"):
    print(tuple(r))
print('--- members per cohort ---')
for r in c.execute("SELECT cohort_id,count(*) FROM forward_member GROUP BY 1 ORDER BY 2 DESC LIMIT 30"):
    print(tuple(r))
print('--- obs per cohort (matured) ---')
for r in c.execute("SELECT cohort_id,status,count(*) FROM forward_observation GROUP BY 1,2 ORDER BY 1"):
    print(tuple(r))
