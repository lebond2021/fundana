
import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
print("matured by horizon", [dict(r) for r in c.execute("SELECT horizon_days, COUNT(*) n FROM forward_observation WHERE status='matured' GROUP BY 1")])
print("cohorts", [(r[0], r[1]) for r in c.execute("SELECT cohort_id, business_date FROM forward_cohort ORDER BY business_date")])
tabs = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%board%'")]
print("board tables", tabs)
for t in tabs:
    print(t, [r[1] for r in c.execute("PRAGMA table_info(%s)"%t)])
print("freeze sample", c.execute("SELECT freeze_json FROM forward_cohort ORDER BY business_date LIMIT 1").fetchone()[0][:400])
