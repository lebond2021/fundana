import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
ds = [r[0] for r in c.execute("SELECT DISTINCT nav_date FROM fund_nav_daily ORDER BY nav_date DESC LIMIT 42")]
print("dates", len(ds), ds[:6], ds[-3:])
print("runs")
for r in c.execute("SELECT run_id, mode, started_at, status FROM run WHERE started_at>='2026-12-01' ORDER BY started_at"):
    print(" ", r[0][:18], r[1], r[2], r[3])
print("xcheck", [dict(r) for r in c.execute("SELECT business_date, date_class, COUNT(*) n FROM nav_cross_check WHERE business_date>='2026-11-25' GROUP BY business_date, date_class ORDER BY business_date DESC LIMIT 6")])
print("navrows", [dict(r) for r in c.execute("SELECT nav_date, COUNT(*) n FROM fund_nav_daily WHERE nav_date>='2026-12-07' GROUP BY nav_date")])
