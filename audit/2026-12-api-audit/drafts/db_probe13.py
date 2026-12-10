
import sqlite3
c = sqlite3.connect("/app/var/db/fundana.db")
def q(s,p=()): return [tuple(r) for r in c.execute(s,p)]
print("metric end_date dist:", q("SELECT end_date, COUNT(*), MIN(computed_at), MAX(computed_at) FROM fund_metric WHERE period_days=365 GROUP BY end_date ORDER BY end_date DESC LIMIT 8"))
print("metric_daily as_of dist:", q("SELECT as_of, COUNT(*), MIN(computed_at), MAX(computed_at) FROM fund_metric_daily GROUP BY as_of ORDER BY as_of DESC LIMIT 8"))
print("metric per contract:", q("SELECT formula_contract, end_date, COUNT(*) FROM fund_metric WHERE period_days=365 GROUP BY 1,2 ORDER BY 2 DESC LIMIT 8"))
print("rows with end_date>as_of 12-04 sample:", q("SELECT fcode,end_date,computed_at FROM fund_metric WHERE period_days=365 AND end_date>'2026-12-04' LIMIT 5"))
print("count >12-04:", q("SELECT COUNT(*) FROM fund_metric WHERE period_days=365 AND end_date>'2026-12-04'"))
print("nav 12-05..12-08 rows:", q("SELECT nav_date, COUNT(*) FROM fund_nav_daily WHERE nav_date>='2026-12-05' GROUP BY 1 ORDER BY 1"))
