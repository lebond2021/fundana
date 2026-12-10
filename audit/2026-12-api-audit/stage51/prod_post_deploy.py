
import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
out = {}
out["pubs"] = [dict(r) for r in c.execute("SELECT generation, publication_id, run_id, status, nav_as_of, metric_as_of, context_id, created_at FROM publication ORDER BY generation DESC LIMIT 3")]
out["ctx"] = [dict(r) for r in c.execute("SELECT context_id, run_id, screen_run_id, business_date, nav_as_of, universe_size, covered_on_as_of, coverage_pct, screening_size, monitor_size, unknown_lifecycle, pending_size, stale_size, new_fund_backfill_pct, status, source FROM run_context_v2 ORDER BY business_date DESC LIMIT 2")]
out["attempts"] = [dict(r) for r in c.execute("SELECT attempt_id, run_id, status, generation, revision_id, stage, detail FROM publication_attempt ORDER BY attempt_id DESC LIMIT 3")]
out["runs"] = [dict(r) for r in c.execute("SELECT run_id, mode, status, started_at, finished_at, notes FROM run ORDER BY started_at DESC LIMIT 3")]
out["sr"] = [dict(r) for r in c.execute("SELECT run_id, universe_count, base_pass_count, formal_count, locked_count, published_count, batch_id, context_id, nav_as_of, metric_as_of, business_date FROM screen_run ORDER BY rowid DESC LIMIT 2")]
print("PROD_JSON " + json.dumps(out, ensure_ascii=False))
