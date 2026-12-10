import json, sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
q = lambda s, *a: [dict(r) for r in c.execute(s, a).fetchall()]
out = {}
out["quick_check"] = q("PRAGMA quick_check")[0]
out["schema"] = q("SELECT version, applied_at FROM schema_migration ORDER BY version DESC LIMIT 4")
out["tables"] = q("SELECT COUNT(*) n FROM sqlite_master WHERE type='table'")[0]["n"]
out["pub"] = q("SELECT generation, publication_id, run_id, nav_as_of, status FROM publication ORDER BY generation DESC LIMIT 2")
out["runs_today"] = q("SELECT run_id, mode, status, started_at, finished_at FROM run WHERE started_at>='2026-12-10T15:00:00' ORDER BY started_at")
out["lock"] = q("SELECT * FROM daily_lock")
out["nav_1209"] = q("SELECT COUNT(*) n FROM fund_nav_daily WHERE nav_date='2026-12-09'")[0]["n"]
out["navcols"] = [r["name"] for r in q("PRAGMA table_info(fund_nav_daily)") if r["name"] in ("date_evidence",)]
out["metric_new"] = q("SELECT formula_contract, COUNT(*) n FROM fund_metric WHERE formula_contract LIKE 'fundana-risk-2026.12%' GROUP BY formula_contract")
out["metric_old"] = q("SELECT COUNT(*) n FROM fund_metric WHERE formula_contract='fundana-risk-2026.11.6'")[0]["n"]
out["meta_table"] = q("SELECT COUNT(*) n FROM sqlite_master WHERE type='table' AND name='screen_threshold_meta'")[0]["n"]
print(json.dumps(out, ensure_ascii=False, default=str))
