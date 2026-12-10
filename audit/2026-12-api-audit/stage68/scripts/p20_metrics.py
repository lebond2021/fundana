
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
print("== fund_metric columns ==", [c[1] for c in q("PRAGMA table_info(fund_metric)")])
print("== recent as_of counts by window ==")
for r in q("SELECT as_of, window_days, COUNT(*) n FROM fund_metric WHERE as_of >= '2026-11-28' GROUP BY 1,2 ORDER BY 1 DESC, 2"):
    print(dict(r))
