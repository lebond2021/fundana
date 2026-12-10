import json, sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
q = lambda s: [dict(r) for r in c.execute(s).fetchall()]
out = {
 "schema": q("SELECT version FROM schema_migration ORDER BY version DESC LIMIT 3"),
 "tables": q("SELECT COUNT(*) n FROM sqlite_master WHERE type='table'")[0]["n"],
 "pub": q("SELECT generation, run_id, nav_as_of FROM publication ORDER BY generation DESC LIMIT 1"),
 "nav1209": q("SELECT COUNT(*) n FROM fund_nav_daily WHERE nav_date='2026-12-09'")[0]["n"],
 "metric_new": q("SELECT COUNT(*) n FROM fund_metric WHERE formula_contract='fundana-risk-2026.12.1'")[0]["n"],
 "meta_table": q("SELECT COUNT(*) n FROM sqlite_master WHERE type='table' AND name='screen_threshold_meta'")[0]["n"],
 "lock": q("SELECT lock_name, run_id, released_at, fence FROM daily_lock"),
}
print(json.dumps(out, ensure_ascii=False, default=str))
