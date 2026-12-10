import sqlite3, json
c = sqlite3.connect("file:/p/db/fundana.db?mode=ro", uri=True)
q = lambda s,*a: c.execute(s,a).fetchall()
out = {}
out["total_fund_metric"] = q("SELECT COUNT(*) FROM fund_metric")[0][0]
out["end_date_top"] = q("SELECT end_date, COUNT(*) FROM fund_metric GROUP BY end_date ORDER BY 2 DESC LIMIT 8")
out["incident_written"] = q("SELECT end_date, COUNT(*) FROM fund_metric WHERE computed_at>='2026-12-09T21:30' AND computed_at<'2026-12-09T22:00' GROUP BY end_date")
out["max_end_per_fund_lt_1208"] = q("SELECT COUNT(*) FROM (SELECT fcode, MAX(end_date) m FROM fund_metric GROUP BY fcode) WHERE m<'2026-12-08'")[0][0]
out["funds_total"] = q("SELECT COUNT(DISTINCT fcode) FROM fund_metric")[0][0]
out["daily_cols"] = [r[1] for r in q("PRAGMA table_info(fund_metric_daily)")]
out["daily_asof"] = q("SELECT as_of, COUNT(*) FROM fund_metric_daily GROUP BY as_of ORDER BY 1 DESC LIMIT 5") if "as_of" in [r[1] for r in q("PRAGMA table_info(fund_metric_daily)")] else None
out["snapshot_tables"] = q("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%metric%'")
out["screen_runs_today"] = q("SELECT run_id, business_date, nav_as_of, metric_as_of, status, formula_contract FROM screen_run ORDER BY rowid DESC LIMIT 4")
out["latest_screen_picks"] = q("SELECT run_id, COUNT(*) FROM screen_pick GROUP BY run_id ORDER BY rowid DESC LIMIT 3")
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
