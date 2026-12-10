import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
r = c.execute("SELECT context_id, business_date, nav_as_of, pools_json, created_at FROM run_context_v2 ORDER BY created_at DESC LIMIT 1").fetchone()
d = dict(r)
p = json.loads(d.pop('pools_json'))
cp = p.get('coverage_policy') or {}
print(json.dumps({'ctx': d, 'coverage_policy_keys': list(cp.keys())}, ensure_ascii=False, default=str, indent=1)[:1500])
for k in ('due_covered','due_total','due_coverage_pct','full_covered','full_total','full_coverage_pct','mode','by_class','carryover_missed'):
    if k in cp: print(k, json.dumps(cp[k], ensure_ascii=False)[:400])
print('pool keys', list(p.keys())[:12])