
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print('cols',[r[1] for r in c.execute("PRAGMA table_info(run_context_v2)")])
r=c.execute("SELECT * FROM run_context_v2 ORDER BY created_at DESC LIMIT 2").fetchall()
for row in r:
    d=dict(row)
    pj=json.loads(d.pop('pools_json') or '{}')
    print({k:d[k] for k in d if k!='pools_json'})
    pol=pj.get('coverage_policy') or {}
    print('POL', json.dumps({k:pol.get(k) for k in ('mode','target_date','qualified','blocked_by','due_universe_size','verified_due_covered','exact_date_coverage','expected_disclosure_coverage','by_class','params')}, ensure_ascii=False)[:1800])
    print('SD', json.dumps({k:(pj.get('should_disclose') or {}).get(k) for k in ('size','covered','effective_date','coverage_pct','publish_coverage_pct','publish_qualified')}, ensure_ascii=False))
    print('====')
