import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); c.row_factory = sqlite3.Row
for t in ('publication','publication_gate','publication_attempt','forward_cohort','screen_run','screen_threshold'):
    print('==', t, [r[1] for r in c.execute("PRAGMA table_info(%s)" % t)])
print('== trade/invest tables:', [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE '%trade%' OR name LIKE '%buy%' OR name LIKE '%status%' OR name LIKE '%fee%')")])
print('== forward cohorts:')
for r in c.execute("SELECT cohort_id, business_date, nav_as_of, created_at, status FROM forward_cohort ORDER BY business_date"):
    print(dict(r))
