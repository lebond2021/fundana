
import sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
cols=[r[1] for r in conn.execute('PRAGMA table_info(publication)')]
print('publication cols:', cols)
r=conn.execute('SELECT publication_id, generation, context_id, nav_as_of, metric_as_of, coverage_as_of, coverage_pct, coverage_qualified, coverage_basis FROM publication ORDER BY generation DESC LIMIT 3').fetchall()
for x in r: print(x)
print('ctx latest:', conn.execute('SELECT context_id, business_date, coverage_pct FROM run_context_v2 ORDER BY created_at DESC LIMIT 2').fetchall())
