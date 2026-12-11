import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); c.row_factory = sqlite3.Row
print([r[1] for r in c.execute("PRAGMA table_info(run)")])
print([r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%sched%' OR name LIKE '%publication%'")])
