
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
def q(s,*a): return c.execute(s,a).fetchall()
print("== fund cols ==", [r[1] for r in q("PRAGMA table_info(fund)")])
print("== fund_lifecycle cols ==", [r[1] for r in q("PRAGMA table_info(fund_lifecycle)")])
print("== fund rows ==", q("SELECT COUNT(*) FROM fund")[0][0])
for r in q("SELECT * FROM fund LIMIT 2"):
    print({k: r[k] for k in r.keys()})
print("== lifecycle rows ==", q("SELECT COUNT(*) FROM fund_lifecycle")[0][0])
for r in q("SELECT * FROM fund_lifecycle LIMIT 3"):
    print({k: r[k] for k in r.keys()})
