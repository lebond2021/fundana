import sqlite3,json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)
print([d[1] for d in c.execute("PRAGMA table_info(screen_decision)")])
