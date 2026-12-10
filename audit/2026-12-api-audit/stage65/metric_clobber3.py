import sqlite3, json
a = sqlite3.connect("file:/p/db/fundana.db?mode=ro", uri=True)
q = lambda s,*p: a.execute(s,p).fetchall()
out = {}
out["daily_asof"] = q("SELECT as_of, COUNT(*) FROM fund_metric_daily GROUP BY as_of ORDER BY 1 DESC LIMIT 5")
out["fund_000003_metric"] = q("SELECT period_days, end_date, total_return_pct, computed_at FROM fund_metric WHERE fcode='000003' ORDER BY period_days")
out["invalid_tables"] = [r[0] for r in q("SELECT name FROM sqlite_master WHERE name LIKE '%invalid%'")]
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
