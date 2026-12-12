
import json, sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
row=c.execute("SELECT pools_json, coverage_evidence_json FROM run_context_v2 WHERE context_id='0b52fa3767a4f30ace88b1caea24aaae'").fetchone()
pools=json.loads(row['pools_json']); ev=json.loads(row['coverage_evidence_json'])
print('full_88', ev['full_88'])
print('due_97 num/den/pct/pass', ev['due_97']['num'], ev['due_97']['den'], ev['due_97']['pct'], ev['due_97']['pass'])
print('pool_size', ev['pool_size'], 'qualified', ev['qualified'], 'blocked', ev['blocked_by'])
cp = pools.get('coverage_policy') or {}
print('policy keys subset', {k: cp.get(k) for k in ('mode','target_date','due_universe_size','verified_due_covered','unknown_or_unverified_due','due_pass','full_pass','qualified','due_threshold','full_threshold','unknown_schedule_count')})
dr = cp.get('due_risk') or {}
print('due_risk counts', dr.get('counts'))
print('grace_expiring sample', dr.get('grace_expiring', [])[:5])
print('should_disclose_no_series n', len(dr.get('should_disclose_no_series') or []))
print('not_yet_effective n', len(dr.get('not_yet_effective') or []), dr.get('not_yet_effective', [])[:5])
by_class = cp.get('by_class') or {}
print('by_class', {k: v for k,v in list(by_class.items())[:8]})
