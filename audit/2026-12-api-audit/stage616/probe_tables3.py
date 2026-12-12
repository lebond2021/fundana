
import sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)
for t in ('fund_profile','fund_lifecycle'):
    print(t,[r[1] for r in c.execute("pragma table_info(%s)"%t)])
