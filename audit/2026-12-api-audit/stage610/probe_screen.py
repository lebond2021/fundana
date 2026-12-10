import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
q = lambda s, *a: c.execute(s, a).fetchall()
out = {}
out['run_cols'] = [r[1] for r in q("PRAGMA table_info(screen_run)")]
out['screen_runs'] = q("SELECT run_id, created_at FROM screen_run ORDER BY created_at DESC LIMIT 3")
out['dec_cols'] = [r[1] for r in q("PRAGMA table_info(screen_decision)")]
out['dec_by_run'] = q("SELECT run_id, COUNT(*), SUM(confidence IS NOT NULL), SUM(confidence_available=1), SUM(confidence_scope IS NOT NULL), SUM(data_quality_score IS NOT NULL) FROM screen_decision GROUP BY run_id ORDER BY run_id DESC LIMIT 2")
print(json.dumps(out, ensure_ascii=False, default=str, indent=1)[:3000])