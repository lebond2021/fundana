
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
one = lambda s, p=(): c.execute(s, p).fetchone()[0]

print("== 300 matured-with-1211-nav but unrevised: growth on 12-11")
rows = q("""
SELECT n.growth_pct g, n.unit_nav, COUNT(*) n
FROM forward_observation o
JOIN fund_nav_daily n ON n.fcode=o.fcode AND n.nav_date='2026-12-11'
WHERE o.cohort_id='20261112T073236-screen-34e360' AND o.status='matured' AND o.revision_no=0
GROUP BY 1 ORDER BY 3 DESC LIMIT 10""")
for r in rows: print("   growth=%s n=%s" % (r["g"], r["n"]))
print("   total unrevised with nav", one("SELECT COUNT(*) FROM forward_observation o JOIN fund_nav_daily n ON n.fcode=o.fcode AND n.nav_date='2026-12-11' WHERE o.cohort_id='20261112T073236-screen-34e360' AND o.status='matured' AND o.revision_no=0"))
print("   of which growth is null", one("SELECT COUNT(*) FROM forward_observation o JOIN fund_nav_daily n ON n.fcode=o.fcode AND n.nav_date='2026-12-11' WHERE o.cohort_id='20261112T073236-screen-34e360' AND o.status='matured' AND o.revision_no=0 AND n.growth_pct IS NULL"))
print("   of which growth = 0", one("SELECT COUNT(*) FROM forward_observation o JOIN fund_nav_daily n ON n.fcode=o.fcode AND n.nav_date='2026-12-11' WHERE o.cohort_id='20261112T073236-screen-34e360' AND o.status='matured' AND o.revision_no=0 AND n.growth_pct=0"))
print()
print("== computed_at distribution for that cohort matured")
for r in q("SELECT substr(computed_at,1,16) t, COUNT(*) n FROM forward_observation WHERE cohort_id='20261112T073236-screen-34e360' AND status='matured' GROUP BY 1 ORDER BY 1"):
    print("   ", r["t"], r["n"])
print("== end_date distribution for that cohort matured")
for r in q("SELECT end_date, COUNT(*) n FROM forward_observation WHERE cohort_id='20261112T073236-screen-34e360' AND status='matured' GROUP BY 1 ORDER BY 1"):
    print("   ", r["end_date"], r["n"])
print()
print("== publication recent")
for r in q("SELECT revision_id, created_at, business_date FROM publication ORDER BY rowid DESC LIMIT 8"):
    print("   ", r["created_at"], r["business_date"], str(r["revision_id"])[:12])
print("== run_context / screen_run recent")
for r in q("SELECT run_id, business_date, created_at FROM screen_run ORDER BY rowid DESC LIMIT 6"):
    print("   run", r["business_date"], r["created_at"], r["run_id"][:24])
