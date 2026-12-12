
import sqlite3, json
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
cid='9e1bf771e70f5d8d77fdee306db2986c'
pj = json.loads(c.execute("SELECT pools_json FROM run_context_v2 WHERE context_id=?", (cid,)).fetchone()[0])
cp = pj['coverage_policy']
print('=== coverage_policy ===')
for k,v in cp.items():
    s = json.dumps(v, ensure_ascii=False) if isinstance(v,(list,dict)) else repr(v)
    print('--',k,'::',s[:900])
print()
print('=== date_evidence ===')
print(json.dumps(pj['date_evidence'], ensure_ascii=False)[:1200])
print()
print('=== excluded ===')
print(json.dumps(pj['excluded'], ensure_ascii=False)[:1200])
print()
print('=== should_disclose ===')
print(json.dumps(pj['should_disclose'], ensure_ascii=False)[:1500])
print()
print('=== pools ===')
print(json.dumps(pj['pools'], ensure_ascii=False)[:600])
