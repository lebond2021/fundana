
import sqlite3
c = sqlite3.connect('/app/var/db/fundana.db', timeout=60)
before = c.execute("SELECT COUNT(*) FROM fund").fetchone()[0]
c.execute("DELETE FROM fund WHERE fcode NOT IN (SELECT fcode FROM fund_nav_daily WHERE nav_date='2026-12-09')")
c.commit()
after = c.execute("SELECT COUNT(*) FROM fund").fetchone()[0]
print("fund_before", before, "fund_after", after, "removed", before - after)
