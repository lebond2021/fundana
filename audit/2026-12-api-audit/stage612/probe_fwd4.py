
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
print("distinct cohort in obs:", c.execute("SELECT count(DISTINCT cohort_id) FROM forward_observation").fetchone()[0])
print("orphans:", [tuple(r) for r in c.execute(
  "SELECT cohort_id,count(*) FROM forward_observation WHERE cohort_id NOT IN (SELECT cohort_id FROM forward_cohort) GROUP BY 1")])
print("total obs:", c.execute("SELECT count(*) FROM forward_observation").fetchone()[0])
print("matured total:", c.execute("SELECT count(*) FROM forward_observation WHERE status='matured'").fetchone()[0])
print("computed_at dist:", [tuple(r) for r in c.execute(
  "SELECT substr(computed_at,1,16),status,count(*) FROM forward_observation GROUP BY 1,2 ORDER BY 1")])
print("fwd tables:", [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'forward%'")])
