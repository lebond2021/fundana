import sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)
print([d[1] for d in c.execute("PRAGMA table_info(fund_share_class)")])
print([r for r in c.execute("SELECT * FROM fund_share_class WHERE fcode IN ('020060','020061')")])
print([d[1] for d in c.execute("PRAGMA table_info(screen_pick)")])
