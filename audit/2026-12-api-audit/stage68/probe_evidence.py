import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
for D in ("2026-12-09","2026-12-08","2026-12-04","2026-12-03"):
    rows=conn.execute("SELECT COALESCE(date_evidence,'NULL'), COUNT(*) FROM fund_nav_daily WHERE nav_date=? GROUP BY 1 ORDER BY 2 DESC",(D,)).fetchall()
    print(D, rows)
