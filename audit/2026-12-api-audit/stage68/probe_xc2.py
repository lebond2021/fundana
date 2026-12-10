import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
print("xc_cols", [r[1] for r in conn.execute("PRAGMA table_info(nav_cross_check)")])
print("xc_days", json.dumps([list(x) for x in conn.execute(
    "SELECT business_date, COUNT(*) FROM nav_cross_check GROUP BY business_date ORDER BY business_date")], ensure_ascii=False))
print("xc_1209", json.dumps([list(x) for x in conn.execute(
    "SELECT date_class, COUNT(*) FROM nav_cross_check WHERE business_date='2026-12-09' GROUP BY 1")], ensure_ascii=False))
print("xc_1208", json.dumps([list(x) for x in conn.execute(
    "SELECT date_class, COUNT(*) FROM nav_cross_check WHERE business_date='2026-12-08' GROUP BY 1")], ensure_ascii=False))
print("pub", json.dumps([dict(r) for r in conn.execute(
    "SELECT * FROM publication ORDER BY rowid DESC LIMIT 2")], ensure_ascii=False)[:600])
