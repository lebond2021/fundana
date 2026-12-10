import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c = conn.cursor()
q = lambda s, *a: c.execute(s, a).fetchall()
out = {}
out["schema"] = q("SELECT version FROM schema_migration ORDER BY version DESC LIMIT 1")[0][0]
out["tables"] = q("SELECT count(*) FROM sqlite_master WHERE type='table'")[0][0]
out["nav_1209"] = q("SELECT count(*) FROM fund_nav_daily WHERE nav_date='2026-12-09'")[0][0]
out["nav_1210"] = q("SELECT count(*) FROM fund_nav_daily WHERE nav_date='2026-12-10'")[0][0]
out["nav_1208"] = q("SELECT count(*) FROM fund_nav_daily WHERE nav_date='2026-12-08'")[0][0]
out["evidence_1209"] = q("SELECT date_evidence, count(*) FROM fund_nav_daily WHERE nav_date='2026-12-09' GROUP BY 1")
out["pub"] = q("SELECT generation, publication_id, nav_as_of, status FROM publication ORDER BY generation DESC LIMIT 1")
out["ctx"] = q("SELECT context_id, business_date, nav_as_of, universe_size, covered_on_as_of, coverage_pct FROM run_context_v2 ORDER BY created_at DESC LIMIT 2")
out["runs_today"] = q("SELECT run_id, status, notes FROM run WHERE started_at LIKE '2026-12-10%' ORDER BY started_at")
out["metric_end"] = q("SELECT end_date, count(*) FROM fund_metric GROUP BY 1 ORDER BY 2 DESC LIMIT 3")
out["gap"] = q("SELECT reason, count(*), sum(resolved_at IS NULL) FROM nav_gap_queue GROUP BY 1")
out["lock"] = q("SELECT lock_name, released_at, fence FROM daily_lock")
out["fusion"] = q("SELECT count(*) FROM fusion_event")
print(json.dumps(out, ensure_ascii=False, default=str))
