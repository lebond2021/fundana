import sqlite3, json, sys
sys.path.insert(0, "/app")
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c = conn.cursor()
cols = [r[1] for r in c.execute("PRAGMA table_info(fund_metric_daily)")]
print(json.dumps({"cols": cols}, ensure_ascii=False))
