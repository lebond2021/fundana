
import sqlite3, json
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
cid='9e1bf771e70f5d8d77fdee306db2986c'
pj = json.loads(c.execute("SELECT pools_json FROM run_context_v2 WHERE context_id=?", (cid,)).fetchone()[0])
for k in pj:
    v = pj[k]
    if isinstance(v,(list,dict)):
        print('--',k,'type',type(v).__name__,'len',len(v))
        if isinstance(v,dict):
            print('   keys:', list(v)[:20])
        elif v:
            print('   sample:', json.dumps(v[:3], ensure_ascii=False)[:400])
    else:
        print('--',k,'=',repr(v)[:200])
print()
print('=== coverage_evidence_json keys ===')
ce = json.loads(c.execute("SELECT coverage_evidence_json FROM run_context_v2 WHERE context_id=?", (cid,)).fetchone()[0])
for k in ce:
    v=ce[k]
    print(' ',k, type(v).__name__, (len(v) if isinstance(v,(list,dict)) else repr(v)[:120]))
