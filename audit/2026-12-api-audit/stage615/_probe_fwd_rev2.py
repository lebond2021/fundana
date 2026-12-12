
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
one = lambda s, p=(): c.execute(s, p).fetchone()[0]

print("== revision cohort distribution")
for r in q("SELECT cohort_id, COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 2 DESC"):
    print("  ", r["cohort_id"], r["n"])
print("== revision inputs_version distribution")
for r in q("SELECT inputs_version, COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 2 DESC LIMIT 10"):
    print("  ", r["inputs_version"], r["n"])
print("== revision publication_id distinct", one("SELECT COUNT(DISTINCT publication_id) FROM forward_observation_revision"))
print()
print("== delta stats (new - prev return pct)")
for r in q("SELECT COUNT(*) n, ROUND(MIN(new_return_pct-prev_return_pct),6) mn, ROUND(MAX(new_return_pct-prev_return_pct),6) mx, ROUND(AVG(ABS(new_return_pct-prev_return_pct)),6) avgabs FROM forward_observation_revision WHERE prev_return_pct IS NOT NULL AND new_return_pct IS NOT NULL"):
    print("  n=%s min=%s max=%s avgabs=%s" % (r["n"], r["mn"], r["mx"], r["avgabs"]))
print("== abs delta buckets")
for r in q("SELECT CASE WHEN ABS(new_return_pct-prev_return_pct)<0.01 THEN 'lt0.01' WHEN ABS(new_return_pct-prev_return_pct)<0.1 THEN '0.01-0.1' WHEN ABS(new_return_pct-prev_return_pct)<1 THEN '0.1-1' WHEN ABS(new_return_pct-prev_return_pct)<3 THEN '1-3' WHEN ABS(new_return_pct-prev_return_pct)<5 THEN '3-5' ELSE 'ge5' END b, COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 2 DESC"):
    print("  ", r["b"], r["n"])
print()
print("== top 8 by abs delta")
rows = q("SELECT observation_id, cohort_id, fcode, horizon_days, prev_return_pct, new_return_pct, prev_status, new_status, reason, computed_at, prev_value, new_value FROM forward_observation_revision ORDER BY ABS(new_return_pct-prev_return_pct) DESC LIMIT 8")
for r in rows:
    pv = json.loads(r["prev_value"]); nv = json.loads(r["new_value"])
    print("  ", r["fcode"], "h=%s" % r["horizon_days"], "prev=%s" % r["prev_return_pct"], "new=%s" % r["new_return_pct"], "d=%s" % round(r["new_return_pct"]-r["prev_return_pct"],4))
    print("     prev: start=%s end=%s n_obs=%s gap=%s lag=%s annual=%s mdd=%s rc=%s" % (pv.get("start_date"), pv.get("end_date"), pv.get("n_obs"), pv.get("max_gap_days"), pv.get("start_lag_days"), pv.get("annual_dec"), pv.get("mdd_dec"), pv.get("reason_code")))
    print("     new : start=%s end=%s n_obs=%s gap=%s lag=%s annual=%s mdd=%s rc=%s" % (nv.get("start_date"), nv.get("end_date"), nv.get("n_obs"), nv.get("max_gap_days"), nv.get("start_lag_days"), nv.get("annual_dec"), nv.get("mdd_dec"), nv.get("reason_code")))
print()
print("== 5-fund spot check (revision_no vs rows)")
rows = q("SELECT o.cohort_id, o.fcode, o.horizon_days, o.revision_no, (SELECT COUNT(*) FROM forward_observation_revision r WHERE r.observation_id=o.cohort_id||'|'||o.fcode||'|'||o.horizon_days) k, o.status, o.computed_at, o.last_computed_at, o.total_return_pct FROM forward_observation o WHERE o.revision_no>0 ORDER BY o.fcode LIMIT 5")
for r in rows:
    print("  ", r["fcode"], "h=%s" % r["horizon_days"], "rev_no=%s rows=%s" % (r["revision_no"], r["k"]), "status=%s" % r["status"], "computed=%s" % r["computed_at"], "last=%s" % r["last_computed_at"], "ret=%s" % r["total_return_pct"])
print("== 5-fund spot check (rev_no=0 rows, should have 0 revision rows)")
rows = q("SELECT o.fcode, o.horizon_days, o.revision_no, (SELECT COUNT(*) FROM forward_observation_revision r WHERE r.observation_id=o.cohort_id||'|'||o.fcode||'|'||o.horizon_days) k FROM forward_observation o WHERE o.revision_no=0 ORDER BY o.fcode LIMIT 5")
for r in rows:
    print("  ", r["fcode"], "h=%s" % r["horizon_days"], "rev_no=%s rows=%s" % (r["revision_no"], r["k"]))
