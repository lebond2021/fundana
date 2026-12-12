
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
one = lambda s, p=(): c.execute(s, p).fetchone()[0]

print("== forward_member DDL")
print(one("SELECT sql FROM sqlite_master WHERE type='table' AND name='forward_member'"))
print("== forward_observation DDL")
print(one("SELECT sql FROM sqlite_master WHERE type='table' AND name='forward_observation'"))
print()
print("member_rows", one("SELECT COUNT(*) FROM forward_member"))
print("distinct_cf", one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_member)"))
print("dup_cf", one("SELECT COUNT(*) FROM (SELECT cohort_id,fcode,COUNT(*) n FROM forward_member GROUP BY 1,2 HAVING n>1)"))
print("dup_extra", one("SELECT SUM(n-1) FROM (SELECT cohort_id,fcode,COUNT(*) n FROM forward_member GROUP BY 1,2 HAVING n>1)"))
print("role combos among dup pairs")
for r in q("SELECT roles, COUNT(*) n FROM (SELECT cohort_id,fcode, group_concat(role,'+') roles, COUNT(*) k FROM forward_member GROUP BY 1,2 HAVING k>1) GROUP BY 1 ORDER BY 2 DESC"):
    print("  ", r["roles"], r["n"])
print("role totals")
for r in q("SELECT role, COUNT(*) n FROM forward_member GROUP BY 1 ORDER BY 2 DESC"):
    print("  ", r["role"], r["n"])
print()
print("== join-based counts (the 224,620 grid)")
print("join_all", one("SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode"))
print("join_matured", one("SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode WHERE o.status='matured'"))
print("join_notready", one("SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode WHERE o.status='not_ready'"))
print("member_rows*4", one("SELECT COUNT(*) * 4 FROM forward_member"))
print("grid_distinct*4", one("SELECT COUNT(*) * 4 FROM (SELECT DISTINCT cohort_id,fcode FROM forward_member)"))
print()
print("== matured by horizon (rows, distinct)")
for r in q("SELECT horizon_days h, COUNT(*) n FROM forward_observation WHERE status='matured' GROUP BY 1 ORDER BY 1"):
    print("  ", r["h"], r["n"])
print("== cohorts")
for r in q("SELECT cohort_id, business_date, source, is_revision, revision_of, created_at FROM forward_cohort ORDER BY business_date"):
    print("  ", r["cohort_id"][:28], r["business_date"], r["source"], "rev=%s" % r["is_revision"], "created=%s" % r["created_at"])
