
import sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print("fund cols:",[d[1] for d in c.execute("PRAGMA table_info(fund)")])
