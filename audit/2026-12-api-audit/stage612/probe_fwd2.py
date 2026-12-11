
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print('--- obs horizon30 by status/end_date past ---')
for r in c.execute("""SELECT status, CASE WHEN end_date<='2026-12-10' THEN 'past' ELSE 'future' END e, count(*)
   FROM forward_observation WHERE horizon_days=30 GROUP BY 1,2"""):
    print(tuple(r))
print('--- not_ready horizon30 past by reason ---')
for r in c.execute("""SELECT reason_code,count(*) FROM forward_observation WHERE horizon_days=30 AND status='not_ready' AND end_date<='2026-12-10' GROUP BY 1 ORDER BY 2 DESC"""):
    print(tuple(r))
print('--- matured by cohort ---')
for r in c.execute("""SELECT cohort_id,count(*),min(end_date),max(end_date),min(computed_at),max(computed_at) FROM forward_observation WHERE status='matured' GROUP BY 1 ORDER BY 1"""):
    print(tuple(r))
print('--- orphan obs ---')
print(c.execute("SELECT count(*) FROM forward_observation o WHERE NOT EXISTS(SELECT 1 FROM forward_cohort c WHERE c.cohort_id=o.cohort_id)").fetchone()[0])
print('--- obs per cohort vs members ---')
for r in c.execute("""SELECT o.cohort_id,count(*) obs, (SELECT count(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id) mem
   FROM forward_observation o GROUP BY 1 ORDER BY 1"""):
    print(tuple(r))
