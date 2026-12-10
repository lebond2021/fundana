import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, *a: c.execute(s, a).fetchall()
out = {}
r = dict(q("SELECT run_id, mode, status, started_at, finished_at, notes FROM run ORDER BY started_at DESC LIMIT 1")[0])
try:
    r['notes'] = json.loads(r['notes'])
except Exception:
    r['notes'] = str(r.get('notes'))[:600]
out['run'] = r
sr = dict(q("SELECT run_id, status, universe_count, base_pass_count, formal_count, nav_as_of, metric_as_of, created_at FROM screen_run ORDER BY created_at DESC LIMIT 1")[0])
out['screen_run'] = sr
rid = sr['run_id']
out['dec'] = dict(q("SELECT COUNT(*) n, SUM(confidence IS NOT NULL) conf, SUM(confidence_scope IS NOT NULL) scope, SUM(confidence_available=1) avail, SUM(data_quality_score IS NOT NULL) dq FROM screen_decision WHERE run_id=?", rid)[0])
out['conf_values'] = [dict(x) for x in q("SELECT confidence, COUNT(*) n FROM screen_decision WHERE run_id=? GROUP BY confidence ORDER BY n DESC LIMIT 5", rid)]
out['flags'] = [dict(x) for x in q("SELECT json_extract(data_flags_json,'$.metric_end_date') med, json_extract(data_flags_json,'$.metric_end_date_reason') reason, json_extract(data_flags_json,'$.metric_stale_days') stale, COUNT(*) n FROM screen_decision WHERE run_id=? GROUP BY med, reason, stale ORDER BY n DESC LIMIT 6", rid)]
out['pub'] = [dict(x) for x in q("SELECT generation, publication_id, nav_as_of, created_at FROM publication ORDER BY generation DESC LIMIT 2")]
out['f66'] = dict(q("SELECT COUNT(*) n, SUM(mdd_observed_only=1) obs, SUM(risk_estimable=0) inest, MAX(end_date) max_end FROM fund_metric WHERE period_days=365")[0])
out['fuse_runs'] = q("SELECT run_id, notes FROM run WHERE mode='nav-fuse' ORDER BY started_at DESC LIMIT 2")
out['fs_events'] = [dict(x) for x in q("SELECT * FROM fusion_event ORDER BY rowid DESC LIMIT 3")]
print(json.dumps(out, ensure_ascii=False, default=str, indent=1)[:6000])