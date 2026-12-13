
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
for cid in ('20261101T143258-screen-a4991b','20261113T073226-screen-65c22a','20261212T130215-screen-5606b7','20261211T073802-screen-2e8975'):
    print('==',cid)
    for r in q("""SELECT status,horizon_days,COUNT(*) n,MIN(computed_at) mn_ct,MAX(computed_at) mx_ct,
        MIN(last_computed_at) mn_lct,MAX(last_computed_at) mx_lct
        FROM forward_observation WHERE cohort_id=? GROUP BY status,horizon_days ORDER BY horizon_days,status""",(cid,)):
        print('  ',r)
print('== global: matured rows stamp pairs')
for r in q("""SELECT status,computed_at,last_computed_at,COUNT(*) n FROM forward_observation
    WHERE status='matured' GROUP BY 1,2,3 ORDER BY n DESC LIMIT 12"""):
    print('  ',r)
print('== rows touched at 12-12T22:59:19 by status')
for r in q("""SELECT status,COUNT(*) n FROM forward_observation WHERE last_computed_at LIKE '2026-12-12T22:59:19%' GROUP BY 1"""):
    print('  ',r)
print('== rows with last_computed_at 12-12T13:04 by status')
for r in q("""SELECT status,COUNT(*) n FROM forward_observation WHERE last_computed_at LIKE '2026-12-12T13:04:00%' GROUP BY 1"""):
    print('  ',r)
