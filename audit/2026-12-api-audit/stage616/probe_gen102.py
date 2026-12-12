
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print('--- runs 12-12')
for r in c.execute("SELECT run_id, mode, status, started_at, finished_at, notes FROM run WHERE started_at >= '2026-12-12T00' ORDER BY started_at"):
    print(dict(r))
print('--- publication gen101/102')
for r in c.execute("SELECT * FROM publication WHERE generation IN (101,102)"):
    d=dict(r); 
    for k in ('manifest_sha256','revision_path'):
        d[k]=str(d.get(k))[:40]
    print(json.dumps(d, ensure_ascii=False, default=str)[:1200])
print('--- screen_run for 12-12 runs')
for r in c.execute("SELECT run_id, context_id, business_date, nav_as_of, coverage_as_of, coverage_evidence_id, coverage_pct, universe_count, formal_count, published_count, status FROM screen_run WHERE created_at >= '2026-12-12T12' ORDER BY created_at"):
    print(dict(r))
print('--- run_context_v2 latest 2')
for r in c.execute("SELECT context_id, business_date, nav_as_of, coverage_pct, coverage_evidence_id, coverage_as_of, created_at FROM run_context_v2 ORDER BY created_at DESC LIMIT 2"):
    print(dict(r))
