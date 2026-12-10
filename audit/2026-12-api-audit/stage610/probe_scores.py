import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)
for t in ('fund_family','fund_share_class','screen_pick'):
    print(t, [r[1] for r in c.execute(f"pragma table_info({t})")])
