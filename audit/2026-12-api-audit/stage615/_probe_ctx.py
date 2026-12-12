
import sqlite3, json
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
cid='9e1bf771e70f5d8d77fdee306db2986c'
r = c.execute("SELECT * FROM run_context_v2 WHERE context_id=?", (cid,)).fetchone()
d = dict(r)
for k,v in d.items():
    if k in ('pools_json','coverage_evidence_json'):
        print('==',k,'len',len(v) if v else 0)
    else:
        print(k,'=',repr(v)[:300])
print()
if d.get('pools_json'):
    pj = json.loads(d['pools_json'])
    print('pools keys:', list(pj)[:40])
    print(json.dumps(pj, ensure_ascii=False)[:3000])
