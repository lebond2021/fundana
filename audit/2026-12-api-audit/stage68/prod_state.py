import json, sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
q = lambda s, *a: [dict(r) for r in c.execute(s, a).fetchall()]
out = {}
out["schema"] = q("SELECT version, applied_at FROM schema_migration ORDER BY version DESC LIMIT 3")
out["tables"] = q("SELECT COUNT(*) n FROM sqlite_master WHERE type='table'")[0]["n"]
out["pub"] = q("SELECT generation, publication_id, run_id, nav_as_of, metric_as_of, status, created_at FROM publication ORDER BY generation DESC LIMIT 3")
out["runs"] = q("SELECT run_id, mode, status, started_at, finished_at, notes FROM run ORDER BY started_at DESC LIMIT 8")
out["ctx"] = q("SELECT context_id, run_id, business_date, nav_as_of, metric_as_of, universe_size, covered_on_as_of, coverage_pct, created_at FROM run_context_v2 ORDER BY created_at DESC LIMIT 4")
out["lock"] = q("SELECT * FROM daily_lock")
out["nav"] = q("SELECT nav_date, COUNT(*) n FROM fund_nav_daily WHERE nav_date>='2026-12-04' GROUP BY nav_date ORDER BY nav_date")
out["metric"] = q("SELECT end_date, formula_contract, COUNT(*) n FROM fund_metric WHERE end_date>='2026-12-01' GROUP BY end_date, formula_contract")
out["daily"] = q("SELECT as_of, COUNT(*) n FROM fund_metric_daily WHERE as_of>='2026-12-04' GROUP BY as_of")
out["fusion"] = q("SELECT fusion_id, at, source, as_of, inserted, retracted, dry_run FROM fusion_event ORDER BY at DESC LIMIT 5")
out["threshold_batch"] = q("SELECT batch_id, frozen_at, formula_contract, screen_contract FROM screen_batch ORDER BY frozen_at DESC LIMIT 3")
print(json.dumps(out, ensure_ascii=False, default=str))
