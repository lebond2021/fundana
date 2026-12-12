
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
one = lambda s, p=(): c.execute(s, p).fetchone()[0]
print("sample zero-growth unrevised rows (end_date advanced, computed_at old)")
for r in q("""SELECT fcode, end_date, n_obs, computed_at, last_computed_at, revision_no, total_return_pct
FROM forward_observation WHERE cohort_id='20261112T073236-screen-34e360' AND status='matured' AND revision_no=0
AND end_date='2026-12-11' ORDER BY fcode LIMIT 5"""):
    print("  ", r["fcode"], r["end_date"], "n_obs=%s" % r["n_obs"], "computed=%s" % r["computed_at"], "last=%s" % r["last_computed_at"], "rev=%s" % r["revision_no"], "ret=%s" % r["total_return_pct"])
print("count rows end_date=12-11 & computed_at like 07:43 & rev=0:",
      one("SELECT COUNT(*) FROM forward_observation WHERE cohort_id='20261112T073236-screen-34e360' AND status='matured' AND revision_no=0 AND end_date='2026-12-11' AND substr(computed_at,1,16)='2026-12-11T07:43'"))
print("count rows end_date=12-11 & rev=0 total:",
      one("SELECT COUNT(*) FROM forward_observation WHERE cohort_id='20261112T073236-screen-34e360' AND status='matured' AND revision_no=0 AND end_date='2026-12-11'"))
print()
print("publication 4fa375a5 meta")
for r in q("SELECT publication_id, run_id, created_at, status, formula_contract, nav_as_of, metric_as_of, generation FROM publication WHERE publication_id='4fa375a56aab495cada8a5ec5306e945'"):
    print("  ", dict(r))
print()
print("== per-horizon matured by cohort (top)")
for r in q("SELECT cohort_id, COUNT(*) n FROM forward_observation WHERE status='matured' GROUP BY 1 ORDER BY 2 DESC LIMIT 5"):
    print("  ", r["cohort_id"][:24], r["n"])
