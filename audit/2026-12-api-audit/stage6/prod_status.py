import json, sqlite3, datetime
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
q = lambda s,*a: [dict(r) for r in c.execute(s,a)]
o = {"queried_at": datetime.datetime.now().isoformat(timespec="seconds")}
o["schema"] = q("SELECT MAX(version) v FROM schema_migration")[0]["v"]
o["generation"] = q("SELECT generation, publication_id, run_id, nav_as_of, metric_as_of, status, created_at FROM publication ORDER BY generation DESC LIMIT 1")
o["tables"] = q("SELECT COUNT(*) n FROM sqlite_master WHERE type='table'")[0]["n"]
o["today_runs"] = q("SELECT run_id, status, substr(notes,1,80) notes, started_at, finished_at FROM run WHERE run_id LIKE '20261209%' ORDER BY run_id")
o["latest_daily_stages_notok"] = q("SELECT stage, status, substr(detail_json,1,300) d FROM run_stage WHERE run_id='20261209T073001-daily-bf3406' AND status<>'ok' ORDER BY seq")
o["latest_screen"] = q("SELECT run_id, business_date, nav_as_of, metric_as_of, universe_count, base_pass_count, formal_count, locked_count, published_count, context_id FROM screen_run ORDER BY created_at DESC LIMIT 2")
o["context"] = q("SELECT context_id, business_date, nav_as_of, metric_as_of, universe_size, covered_on_as_of, coverage_pct, screening_size, monitor_size, unknown_lifecycle, pending_size, stale_size, new_fund_backfill_pct FROM run_context_v2 ORDER BY created_at DESC LIMIT 2")
o["pools"] = q("SELECT reason, COUNT(*) n FROM universe_scope_v2 WHERE context_id=(SELECT context_id FROM run_context_v2 ORDER BY created_at DESC LIMIT 1) GROUP BY reason ORDER BY n DESC")
o["nav_dates"] = q("SELECT nav_date, COUNT(*) n FROM fund_nav_daily WHERE nav_date>='2026-12-03' GROUP BY nav_date ORDER BY nav_date")
o["gaps"] = q("SELECT COUNT(*) open, SUM(gave_up_at IS NOT NULL) gave_up FROM nav_gap_queue WHERE resolved_at IS NULL")
o["gap_reason"] = q("SELECT reason, COUNT(*) n FROM nav_gap_queue WHERE resolved_at IS NULL GROUP BY reason")
o["attempts"] = q("SELECT generation, status, COUNT(*) n FROM publication_attempt GROUP BY generation, status ORDER BY generation DESC LIMIT 8")
o["batches"] = q("SELECT batch_id, kind, status, rows, run_id, nav_as_of, business_date FROM validation_batch ORDER BY started_at DESC LIMIT 3")
o["lock"] = q("SELECT lock_name, owner, run_id, acquired_at, heartbeat_at, released_at, fence FROM daily_lock")
print(json.dumps(o, ensure_ascii=False, indent=1, default=str))
