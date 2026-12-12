
import sqlite3, json, datetime
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
one = lambda s, p=(): c.execute(s, p).fetchone()[0]

print("TODAY_DB", one("SELECT date('now','localtime')"))
print("obs_rows", one("SELECT COUNT(*) FROM forward_observation"))
print("obs_distinct_key", one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode,horizon_days FROM forward_observation)"))
print("obs_distinct_oid", one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id||'|'||fcode||'|'||horizon_days FROM forward_observation)"))
print("member_rows", one("SELECT COUNT(*) FROM forward_member"))
print("member_distinct_cf", one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_member)"))
print("cohort_rows", one("SELECT COUNT(*) FROM forward_cohort"))
print("cohort_distinct", one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id FROM forward_cohort)"))
print("rev_rows", one("SELECT COUNT(*) FROM forward_observation_revision"))
print("rev_distinct_obs", one("SELECT COUNT(*) FROM (SELECT DISTINCT observation_id FROM forward_observation_revision)"))
print("rev_distinct_revid", one("SELECT COUNT(*) FROM (SELECT DISTINCT revision_id FROM forward_observation_revision)"))

print()
print("== status totals")
for r in q("SELECT status, COUNT(*) n FROM forward_observation GROUP BY 1 ORDER BY 2 DESC"):
    print("  ", r["status"], r["n"])
print("== per horizon x status")
for r in q("SELECT horizon_days h, status, COUNT(*) n FROM forward_observation GROUP BY 1,2 ORDER BY 1,2"):
    print("  h=%s %s %s" % (r["h"], r["status"], r["n"]))
print("== reason_code top")
for r in q("SELECT status, reason_code, COUNT(*) n FROM forward_observation GROUP BY 1,2 ORDER BY 3 DESC LIMIT 20"):
    print("  ", r["status"], r["reason_code"], r["n"])
print()
print("== grid: members x horizons")
print("member_x_h", one("SELECT COUNT(*) FROM (SELECT DISTINCT m.cohort_id, m.fcode, h.horizon_days FROM forward_member m CROSS JOIN (SELECT 30 horizon_days UNION SELECT 90 UNION SELECT 180 UNION SELECT 365) h)"))
print("obs_rows_vs_grid_missing", one("SELECT COUNT(*) FROM (SELECT DISTINCT m.cohort_id, m.fcode, h.horizon_days FROM forward_member m CROSS JOIN (SELECT 30 horizon_days UNION SELECT 90 UNION SELECT 180 UNION SELECT 365) h) g LEFT JOIN forward_observation o ON o.cohort_id=g.cohort_id AND o.fcode=g.fcode AND o.horizon_days=g.horizon_days WHERE o.cohort_id IS NULL"))
print("obs_orphan_no_member", one("SELECT COUNT(*) FROM forward_observation o LEFT JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE m.cohort_id IS NULL"))
print("obs_orphan_no_cohort", one("SELECT COUNT(*) FROM forward_observation o LEFT JOIN forward_cohort c2 ON c2.cohort_id=o.cohort_id WHERE c2.cohort_id IS NULL"))
print("obs_extra_horizon", one("SELECT COUNT(*) FROM forward_observation WHERE horizon_days NOT IN (30,90,180,365)"))
