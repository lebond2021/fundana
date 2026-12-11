
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
print("rows per fund in window:", [tuple(r) for r in c.execute(
 "SELECT fcode,count(*) FROM fund_nav_daily WHERE nav_date BETWEEN '2026-09-21' AND '2026-12-10' GROUP BY fcode ORDER BY 2 DESC LIMIT 5")])
print("distinct dates:", c.execute("SELECT count(DISTINCT nav_date) FROM fund_nav_daily WHERE nav_date BETWEEN '2026-09-21' AND '2026-12-10'").fetchone()[0])
print("total rows in window:", c.execute("SELECT count(*) FROM fund_nav_daily WHERE nav_date BETWEEN '2026-09-21' AND '2026-12-10'").fetchone()[0])
print("dup check:", [tuple(r) for r in c.execute("SELECT fcode,nav_date,count(*) c FROM fund_nav_daily WHERE nav_date='2026-12-10' GROUP BY 1,2 ORDER BY c DESC LIMIT 3")])
print("cols:", [d[1] for d in c.execute("PRAGMA table_info(fund_nav_daily)")])
