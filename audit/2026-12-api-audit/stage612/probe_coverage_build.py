import json, sqlite3
from fundana import coverage_evidence as ce
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
row = c.execute("SELECT run_id, context_id, business_date, nav_as_of, pools_json FROM run_context_v2 ORDER BY created_at DESC LIMIT 1").fetchone()
pools = json.loads(row['pools_json'])
cp = pools.get('coverage_policy') or {}
sd = pools.get('should_disclose') or {}
ev = ce.from_pools(pools, business_date=row['business_date'], nav_as_of=row['nav_as_of'],
                   universe_hash=None, context_id=row['context_id'], computed_at='2026-12-11T14:45:00+08:00')
print(json.dumps({"run": row['run_id'], "nav_as_of": row['nav_as_of'], "business_date": row['business_date'],
                  "policy_target": cp.get('target_date'), "policy_qualified": cp.get('qualified'),
                  "status": ev.get('status'), "qualified": ev.get('qualified'),
                  "target_nav_date": ev.get('target_nav_date'), "eligible_nav_date": ev.get('eligible_nav_date'),
                  "blocked_by": ev.get('blocked_by'), "denominators_ok": ev.get('denominator_sums_ok'),
                  "full": ev.get('full_88'), "due": ev.get('due_97'), "legacy": ev.get('legacy_90'),
                  "consistency": ev.get('consistency'), "evidence_id": ev.get('evidence_id')},
                 ensure_ascii=False, indent=1))
