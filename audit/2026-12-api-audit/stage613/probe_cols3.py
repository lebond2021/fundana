
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
cols = [r[1] for r in conn.execute("PRAGMA table_info(fund_buyable_daily)")]
print(cols)
