import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); c.row_factory = sqlite3.Row
print('== publications')
for r in c.execute("SELECT generation, publication_id, nav_as_of, metric_as_of, created_at, revision_path, status FROM publication ORDER BY generation DESC LIMIT 8"):
    print(dict(r))
print('== forward cohorts')
for r in c.execute("SELECT cohort_id, business_date, publication_id, run_id, universe_count, investable_count, created_at FROM forward_cohort ORDER BY business_date"):
    print(dict(r))
print('== forward_observation status counts')
for r in c.execute("SELECT status, reason_code, COUNT(*) n FROM forward_observation GROUP BY status, reason_code"):
    print(dict(r))
