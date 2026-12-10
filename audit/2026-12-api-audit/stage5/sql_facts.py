import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
out = {}
def q(sql, p=()):
    return [dict(r) for r in c.execute(sql, p)]

out["scope_rows_by_bd"] = q("SELECT business_date, COUNT(*) n, SUM(included) inc FROM universe_scope GROUP BY 1 ORDER BY 1 DESC LIMIT 3")
out["scope_reasons"] = q("SELECT reason, COUNT(*) n FROM universe_scope WHERE business_date=(SELECT MAX(business_date) FROM universe_scope) GROUP BY 1 ORDER BY 2 DESC")
out["run_context"] = q("SELECT business_date, nav_as_of, universe_size, covered_on_as_of, coverage_pct, screen_run_id FROM run_context ORDER BY business_date DESC LIMIT 3")
out["nav_latest"] = q("SELECT nav_date, COUNT(*) n FROM fund_nav_daily WHERE nav_date >= '2026-12-01' GROUP BY 1 ORDER BY 1")
out["active_no_nav"] = q("SELECT COUNT(*) n FROM fund f WHERE COALESCE(f.fund_status,'') NOT IN ('liquidated','merged') AND NOT EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)")
out["universe_scope_v2"] = q("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%v2%'")
out["schema"] = q("SELECT version FROM schema_migration ORDER BY version DESC LIMIT 3")
print(json.dumps(out, ensure_ascii=False, indent=2))
