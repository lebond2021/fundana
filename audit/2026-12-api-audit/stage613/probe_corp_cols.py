
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
names = [r[1] for r in conn.execute("PRAGMA table_info(fund_corporate_action)")]
print("corp:", names)
print("decision:", [r[1] for r in conn.execute("PRAGMA table_info(screen_decision)")])
