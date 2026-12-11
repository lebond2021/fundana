
import sqlite3
p=r'C:/Users/nick/Documents/fund/fund/backups/20261210T213359-daily/fundana.db'
c=sqlite3.connect('file:'+p+'?mode=ro',uri=True)
print('matured',c.execute("SELECT count(*) FROM forward_observation WHERE status='matured'").fetchone()[0])
print('by cohort',[tuple(r) for r in c.execute("SELECT cohort_id,count(*) FROM forward_observation WHERE status='matured' GROUP BY 1")])
print('cohorts',c.execute("SELECT count(*) FROM forward_cohort").fetchone()[0])
print('status/horizon',[tuple(r) for r in c.execute("SELECT status,horizon_days,count(*) FROM forward_observation GROUP BY 1,2")])
