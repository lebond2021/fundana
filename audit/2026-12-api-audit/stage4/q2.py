
import sqlite3
c=sqlite3.connect('/app/var/db/fundana.db')
for t in ('fund','fund_nav_daily'):
    print(t)
    for r in c.execute("PRAGMA table_info(%s)"%t):
        print('  ', r[1], r[2], 'notnull' if r[3] else '', 'default=%s'%r[4] if r[4] is not None else '')
