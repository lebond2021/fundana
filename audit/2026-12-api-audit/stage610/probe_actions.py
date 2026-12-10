
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); c.row_factory = sqlite3.Row
names = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY 1")]
print("tables", len(names))
print([n for n in names if any(k in n for k in ("divid","action","split","event","corp"))])
for t in ("fund_dividend","fund_corporate_action","fund_split"):
    if t in names:
        n = c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
        print(t, n, [r[1] for r in c.execute("PRAGMA table_info(%s)" % t)])
