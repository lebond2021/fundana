
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); c.row_factory = sqlite3.Row
print('run cols', [r[1] for r in c.execute('PRAGMA table_info(run)')])
r = c.execute("SELECT * FROM run ORDER BY created_at DESC LIMIT 3").fetchall()
for x in r:
    d = {k: (str(x[k])[:70] if x[k] is not None else None) for k in x.keys() if k not in ('pools_json','gate_json','notes')}
    print(d)
    if 'pools_json' in x.keys() and x['pools_json']:
        p = json.loads(x['pools_json'])
        cp = p.get('coverage_policy') or {}
        print('  cov', json.dumps({k:v for k,v in cp.items() if not isinstance(v,(list,dict))}, ensure_ascii=False)[:600])
        print('  by_class', json.dumps(cp.get('by_class'), ensure_ascii=False)[:500])
    if 'gate_json' in x.keys() and x['gate_json']:
        g = json.loads(x['gate_json'])
        print('  gate', json.dumps(g, ensure_ascii=False)[:600])
