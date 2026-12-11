
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
row = c.execute("SELECT generation, publication_id, run_id, nav_as_of, pools_json, gate_json FROM publication ORDER BY generation DESC LIMIT 1").fetchone()
print(dict((k,row[k]) for k in row.keys() if k not in ('pools_json','gate_json')))
p = json.loads(row['pools_json'] or '{}')
cp = p.get('coverage_policy') or {}
print('coverage_policy keys', list(cp)[:12])
print(json.dumps({k:v for k,v in cp.items() if not isinstance(v,(list,dict))}, ensure_ascii=False, indent=1)[:1200])
print('by_class', json.dumps(cp.get('by_class'), ensure_ascii=False)[:800])
g = json.loads(row['gate_json'] or '{}')
print('gate', json.dumps({k:g[k] for k in list(g)[:14]}, ensure_ascii=False)[:900])
