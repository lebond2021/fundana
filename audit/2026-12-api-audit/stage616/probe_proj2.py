import json, sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
q = lambda s, *a: [dict(r) for r in conn.execute(s, a)]
out = {}
out['screen_run_null'] = q("SELECT COUNT(*) n FROM screen_run WHERE coverage_pct IS NULL")[0]['n']
out['screen_run_total'] = q("SELECT COUNT(*) n FROM screen_run")[0]['n']
out['filled'] = q("SELECT run_id, context_id, coverage_as_of, coverage_evidence_id, coverage_pct FROM screen_run WHERE coverage_pct IS NOT NULL ORDER BY run_id")
out['proj'] = q("SELECT run_id, context_id, coverage_as_of, coverage_evidence_id, coverage_pct, coverage_qualified, coverage_basis, source, written_at FROM screen_run_coverage_projection ORDER BY run_id")
rows = q("SELECT run_id, provenance_json FROM screen_run_coverage_projection ORDER BY run_id")
out['provenance'] = [{'run_id': r['run_id'], 'provenance': json.loads(r['provenance_json'] or '{}')} for r in rows]
out['alias'] = q("SELECT alias_id, point_id, path, reason FROM recovery_point_alias")
out['tables'] = q("SELECT COUNT(*) n FROM sqlite_master WHERE type='table'")[0]['n']
print(json.dumps(out, ensure_ascii=False, indent=1))
