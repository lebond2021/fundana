
import sqlite3
p=r'C:/Users/nick/Documents/fund/fund/backups/20261211T074346-daily/fundana.db'
c=sqlite3.connect('file:'+p+'?mode=ro',uri=True)
print('matured',c.execute("SELECT count(*) FROM forward_observation WHERE status='matured'").fetchone()[0])
print('cohorts',c.execute("SELECT count(*) FROM forward_cohort").fetchone()[0])
print('by cohort',[tuple(r) for r in c.execute("SELECT cohort_id,count(*) FROM forward_observation WHERE status='matured' GROUP BY 1 ORDER BY 1")])
print('total obs',c.execute("SELECT count(*) FROM forward_observation").fetchone()[0])
print('computed_at',[tuple(r) for r in c.execute("SELECT substr(computed_at,1,16),count(*) FROM forward_observation WHERE status='matured' GROUP BY 1")])
