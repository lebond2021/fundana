
import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
for t in ("fund_metric_daily","fund_metric"):
    cols = [r[1] for r in conn.execute("PRAGMA table_info(%s)"%t)]
    print(t, len(cols), cols)
print("schema", conn.execute("PRAGMA user_version").fetchone())
