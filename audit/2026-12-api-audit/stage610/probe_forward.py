
import sqlite3, json, collections
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
print("== cohorts ==")
for r in c.execute("SELECT cohort_id, business_date, source, created_at, universe_count, investable_count FROM forward_cohort ORDER BY business_date"):
    print(r["business_date"], r["source"], r["created_at"], r["cohort_id"][:28], r["universe_count"], r["investable_count"])
print("== obs by status/reason/horizon ==")
for r in c.execute("SELECT horizon_days, status, reason_code, COUNT(*) n FROM forward_observation GROUP BY 1,2,3 ORDER BY 1,4 DESC"):
    print(r["horizon_days"], r["status"], r["reason_code"], r["n"])
print("== total ==", c.execute("SELECT COUNT(*) FROM forward_observation").fetchone()[0])
print("== members by role ==")
for r in c.execute("SELECT role, COUNT(*) n FROM forward_member GROUP BY 1"): print(r["role"], r["n"])
print("== max nav date ==", c.execute("SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()[0])
print("== today ==", c.execute("SELECT datetime('now','+8 hours')").fetchone()[0])
