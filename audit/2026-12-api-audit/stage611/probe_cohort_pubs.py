
import sqlite3, os
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
print("cohorts with pub", [dict(r) for r in c.execute("SELECT COUNT(*) n, SUM(publication_id IS NOT NULL) has FROM forward_cohort")])
print([dict(r) for r in c.execute("SELECT cohort_id, business_date, publication_id FROM forward_cohort ORDER BY business_date")][:5])
tabs=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE 'screen%' OR name LIKE '%tracker%' OR name LIKE '%decision%')")]
print("tables", tabs)
for t in tabs:
    n=c.execute("SELECT COUNT(*) FROM %s"%t).fetchone()[0]
    print(t, n, [r[1] for r in c.execute("PRAGMA table_info(%s)"%t)][:12])
