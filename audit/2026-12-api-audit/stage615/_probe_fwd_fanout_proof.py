
import sqlite3, json
from collections import Counter
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
one = lambda s, p=(): c.execute(s, p).fetchone()[0]

out = {}
out["extra_rows_by_horizon"] = [dict(r) for r in q("""
SELECT o.horizon_days, COUNT(*) join_rows, COUNT(DISTINCT o.cohort_id||'|'||o.fcode) distinct_pairs
FROM forward_observation o
JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode
GROUP BY 1 ORDER BY 1""")]
out["mult_dist"] = [dict(r) for r in q("""
SELECT mult, COUNT(*) pairs, SUM(mult-1) extra FROM (
  SELECT cohort_id, fcode, COUNT(*) mult FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1
) GROUP BY mult ORDER BY mult""")]
out["dup_pairs_by_30d_status"] = [dict(r) for r in q("""
WITH d AS (SELECT cohort_id, fcode, COUNT(*) mult FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)
SELECT COALESCE(o.status,'no_30d_row') st, COUNT(*) pairs, SUM(d.mult-1) extra_pairs
FROM d LEFT JOIN forward_observation o ON o.cohort_id=d.cohort_id AND o.fcode=d.fcode AND o.horizon_days=30
GROUP BY 1""")]
out["dup_role_combos"] = [dict(r) for r in q("""
WITH d AS (SELECT cohort_id, fcode FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)
SELECT m.role, COUNT(*) rows, COUNT(DISTINCT m.cohort_id||'|'||m.fcode) pairs
FROM forward_member m JOIN d ON d.cohort_id=m.cohort_id AND d.fcode=m.fcode
GROUP BY 1""")]
out["formal_pairs_total"] = one("SELECT COUNT(DISTINCT cohort_id||'|'||fcode) FROM forward_member WHERE role='formal'")
out["matured_pairs_formal"] = one("""SELECT COUNT(*) FROM forward_observation o WHERE o.status='matured'
AND EXISTS (SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='formal')""")
out["check"] = {"224620-1722": 224620-1722, "3959+19469": 3959+19469, "1898+3*5857": 1898+3*5857}
print(json.dumps(out, ensure_ascii=False, indent=1))
