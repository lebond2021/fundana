
import sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
print("== by end_date/period (recent) ==")
for r in q("""SELECT end_date, period_days, COUNT(*) n,
  SUM(CASE WHEN positive_ratio_pct IS NULL THEN 1 ELSE 0 END) pos_null,
  SUM(CASE WHEN non_negative_ratio_pct IS NULL THEN 1 ELSE 0 END) nn_null,
  SUM(CASE WHEN sharpe IS NULL THEN 1 ELSE 0 END) sharpe_null
FROM fund_metric WHERE end_date >= '2026-11-28' GROUP BY 1,2 ORDER BY 1 DESC,2"""):
    print(dict(r))
