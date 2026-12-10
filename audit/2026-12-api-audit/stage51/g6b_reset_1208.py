
import sqlite3
db = "/restore/var/db/fundana.db"
c = sqlite3.connect(db)
c.execute("PRAGMA journal_mode=WAL")
n1 = c.execute("DELETE FROM fund_nav_daily WHERE nav_date='2026-12-08'").rowcount
c.commit()
print("deleted_nav_1208", n1)
print("max_nav_date", c.execute("SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()[0])
print("lock", c.execute("SELECT lock_name, owner, fence, released_at FROM daily_lock").fetchall())
print("ctx_v2", c.execute("SELECT context_id, business_date, status, coverage_pct FROM run_context_v2 ORDER BY business_date DESC LIMIT 3").fetchall())
c.close()
