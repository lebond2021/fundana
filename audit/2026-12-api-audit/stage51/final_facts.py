
import json, sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
q = lambda s: c.execute(s).fetchall()
out = {}
out['schema'] = q("SELECT version, applied_at FROM schema_migration ORDER BY rowid DESC LIMIT 1")
out['publication'] = q("SELECT generation, publication_id, run_id, status, nav_as_of, metric_as_of, context_id FROM publication ORDER BY generation DESC LIMIT 2")
out['attempts'] = q("SELECT attempt_id, run_id, generation, status FROM publication_attempt ORDER BY attempt_id DESC LIMIT 4")
out['run_context_v2'] = q("SELECT context_id, business_date, nav_as_of, universe_size, covered_on_as_of, coverage_pct, screening_size, monitor_size, unknown_lifecycle, status, source FROM run_context_v2 ORDER BY created_at DESC LIMIT 2")
out['validation_batch'] = q("SELECT batch_id, kind, business_date, nav_as_of, status, rows FROM validation_batch ORDER BY started_at DESC LIMIT 3")
out['daily_lock'] = q("SELECT lock_name, owner, fence, released_at FROM daily_lock")
out['counts'] = {t: q("SELECT COUNT(*) FROM %s" % t)[0][0] for t in ('fund','fund_nav_daily','screen_run','nav_cross_check','raw_object','fund_metric','publication','run_context_v2','validation_batch')}
out['raw_origin'] = q("SELECT origin, COUNT(*) FROM raw_object GROUP BY origin")
out['gap'] = q("SELECT reason, COUNT(*), SUM(CASE WHEN gave_up_at IS NOT NULL THEN 1 ELSE 0 END) FROM nav_gap_queue GROUP BY reason")
out['runs_1208'] = q("SELECT run_id, mode, status, notes, started_at, finished_at FROM run WHERE run_id LIKE '20261208%' ORDER BY started_at DESC LIMIT 6")
out['nav_1208'] = q("SELECT COUNT(*) FROM fund_nav_daily WHERE nav_date='2026-12-08'")[0][0]
out['metric_daily_1208'] = q("SELECT COUNT(*) FROM fund_metric_daily WHERE as_of='2026-12-08'")[0][0]
print("FACTS_JSON " + json.dumps(out, ensure_ascii=False, default=str))
