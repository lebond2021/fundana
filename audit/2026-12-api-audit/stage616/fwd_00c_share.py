
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)
print(c.execute("SELECT sql FROM sqlite_master WHERE name='fund_share_class'").fetchone()[0])
print(c.execute("SELECT COUNT(*) FROM fund_share_class").fetchone()[0])
print([d[0] for d in c.execute("SELECT * FROM fund_share_class LIMIT 1").description])
for r in c.execute("SELECT * FROM fund_share_class LIMIT 3"): print(r)
