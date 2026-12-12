
import sqlite3, json
from datetime import date
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
one = lambda s, p=(): c.execute(s, p).fetchone()[0]

print("== migration 0065 applied")
for r in q("SELECT * FROM schema_migration WHERE version LIKE '0065%' OR version LIKE '%0065%'"):
    print("  ", dict(r))
print("== schema_migration cols", [r["name"] for r in q("PRAGMA table_info(schema_migration)")])

print()
print("== per-cohort inflation")
rows = q("""
SELECT c2.cohort_id, c2.business_date,
  (SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id=c2.cohort_id) obs_rows,
  (SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode WHERE m.cohort_id=c2.cohort_id) join_rows,
  (SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id=c2.cohort_id AND o.status='matured') mat_rows,
  (SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode WHERE m.cohort_id=c2.cohort_id AND o.status='matured') mat_join,
  (SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id=c2.cohort_id AND o.revision_no>0) rev_obs,
  (SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode WHERE m.cohort_id=c2.cohort_id AND o.revision_no>0) rev_join
FROM forward_cohort c2 ORDER BY c2.business_date
""")
tot = dict(obs_rows=0, join_rows=0, mat_rows=0, mat_join=0, rev_obs=0, rev_join=0)
for r in rows:
    for k in tot: tot[k] += r[k]
    print("  %s %s obs=%s join=%s matured=%s/%s rev=%s/%s" % (r["business_date"], r["cohort_id"][:24], r["obs_rows"], r["join_rows"], r["mat_rows"], r["mat_join"], r["rev_obs"], r["rev_join"]))
print("  TOTAL", tot)
print()
print("== revised cohort detail: 20261112T073236-screen-34e360")
print("  matured distinct", one("SELECT COUNT(*) FROM forward_observation WHERE cohort_id='20261112T073236-screen-34e360' AND status='matured'"))
print("  matured join", one("SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode WHERE m.cohort_id='20261112T073236-screen-34e360' AND o.status='matured'"))
print("  members rows", one("SELECT COUNT(*) FROM forward_member WHERE cohort_id='20261112T073236-screen-34e360'"))
print("  distinct cf", one("SELECT COUNT(*) FROM (SELECT DISTINCT fcode FROM forward_member WHERE cohort_id='20261112T073236-screen-34e360')"))
print()
print("== trail new_value equals current row?")
bad = 0; tot2 = 0
for r in q("SELECT r.observation_id, r.new_value, o.status, o.total_return_pct, o.end_date, o.n_obs FROM forward_observation_revision r JOIN forward_observation o ON o.cohort_id||'|'||o.fcode||'|'||o.horizon_days = r.observation_id"):
    tot2 += 1
    nv = json.loads(r["new_value"])
    if nv.get("status") != r["status"] or abs((nv.get("total_return_pct") or 0) - (r["total_return_pct"] or 0)) > 1e-9 or nv.get("end_date") != r["end_date"]:
        bad += 1
        if bad <= 3:
            print("  MISMATCH", r["observation_id"], nv.get("status"), r["status"], nv.get("total_return_pct"), r["total_return_pct"], nv.get("end_date"), r["end_date"])
print("  checked=%s mismatch=%s" % (tot2, bad))
print()
print("== prev_value vs new_value delta fields for top8")
for r in q("SELECT observation_id, fcode, prev_value, new_value FROM forward_observation_revision ORDER BY ABS(new_return_pct-prev_return_pct) DESC LIMIT 8"):
    pv = json.loads(r["prev_value"]); nv = json.loads(r["new_value"])
    diff = {k: (pv.get(k), nv.get(k)) for k in pv if pv.get(k) != nv.get(k)}
    print("  ", r["fcode"], diff)
