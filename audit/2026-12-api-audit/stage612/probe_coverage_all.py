import json, sqlite3
from fundana import coverage_evidence as ce
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
rows = list(c.execute("SELECT run_id, context_id, business_date, nav_as_of, pools_json, created_at FROM run_context_v2 ORDER BY created_at DESC LIMIT 12"))
out = []
for r in rows:
    pools = json.loads(r['pools_json'] or '{}')
    try:
        ev = ce.from_pools(pools, business_date=r['business_date'], nav_as_of=r['nav_as_of'],
                           universe_hash=None, context_id=r['context_id'], computed_at='2026-12-11T14:47:00+08:00')
        out.append({"run_id": r['run_id'], "business_date": r['business_date'], "nav_as_of": r['nav_as_of'],
                    "created_at": r['created_at'], "status": ev.get('status'), "qualified": ev.get('qualified'),
                    "target": ev.get('target_nav_date'), "blocked_by": ev.get('blocked_by'),
                    "full_pct": (ev.get('full_88') or {}).get('pct'), "due_pct": (ev.get('due_97') or {}).get('pct'),
                    "evidence_id": ev.get('evidence_id')})
    except Exception as exc:
        out.append({"run_id": r['run_id'], "error": "%s: %s" % (type(exc).__name__, exc)})
print(json.dumps(out, ensure_ascii=False, indent=1))
