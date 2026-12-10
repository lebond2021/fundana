import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
print([r[0] for r in rows])
print("nav max/min:", conn.execute("SELECT MAX(nav_date), MIN(nav_date), COUNT(*) FROM fund_nav_daily").fetchone())
print("distinct dates last 12:", [r[0] for r in conn.execute("SELECT DISTINCT nav_date FROM fund_nav_daily ORDER BY nav_date DESC LIMIT 12")])
print("cols fund_nav_daily:", [r[1] for r in conn.execute("PRAGMA table_info(fund_nav_daily)")])
print("cols fund:", [r[1] for r in conn.execute("PRAGMA table_info(fund)")])
