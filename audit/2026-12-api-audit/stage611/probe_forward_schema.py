
import sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory=sqlite3.Row
for t in ("forward_cohort","forward_observation"):
    print(t, [r[1] for r in c.execute("PRAGMA table_info(%s)"%t)])
print(c.execute("SELECT COUNT(*) FROM forward_cohort").fetchone()[0], c.execute("SELECT COUNT(*) FROM forward_observation").fetchone()[0])
print(dict(c.execute("SELECT * FROM forward_cohort ORDER BY business_date DESC LIMIT 1").fetchone()))
print(dict(c.execute("SELECT * FROM forward_observation LIMIT 1").fetchone()))
print([dict(r) for r in c.execute("SELECT status, COUNT(*) n FROM forward_observation GROUP BY 1")])
print([dict(r) for r in c.execute("SELECT horizon_days, COUNT(*) n FROM forward_observation GROUP BY 1")])
