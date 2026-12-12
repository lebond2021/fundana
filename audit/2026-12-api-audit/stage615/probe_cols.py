import sqlite3
conn=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
print([r[1] for r in conn.execute('PRAGMA table_info(screen_pick)')])
print([r[1] for r in conn.execute('PRAGMA table_info(screen_run)')])
