
import json,sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
ctx=dict(c.execute("select * from run_context_v2 order by business_date desc limit 1").fetchone())
pj=json.loads(ctx['pools_json'] or '{}')
print('top keys:', sorted(pj.keys()))
for k,v in pj.items():
    print(k, type(v).__name__, (len(v) if isinstance(v,(list,dict)) else v))
sd=pj.get('should_disclose') or {}
print('sd keys:', sorted(sd.keys()))
print('candidates len:', len(pj.get('candidates') or []), 'preview:', (pj.get('candidate_preview') or [])[:3])
