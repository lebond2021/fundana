
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)
for t in ('forward_observation','forward_observation_revision','forward_cohort','forward_member'):
    print(t, [(r[1],r[2]) for r in c.execute("PRAGMA table_info(%s)"%t)])
