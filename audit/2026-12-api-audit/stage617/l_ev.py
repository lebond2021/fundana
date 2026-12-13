
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
CTX='0b52fa3767a4f30ace88b1caea24aaae'
r=c.execute('select pools_json, coverage_evidence_json from run_context_v2 where context_id=?',(CTX,)).fetchone()
pools=json.loads(r['pools_json']); ev=json.loads(r['coverage_evidence_json'])
print('POOLS top keys:', list(pools.keys()))
for k,v in pools.items():
    if isinstance(v,(dict,list)):
        print(' ',k,type(v).__name__, (list(v.keys())[:12] if isinstance(v,dict) else len(v)))
    else:
        print(' ',k,'=',v)
print()
print('COVERAGE EVIDENCE keys:', list(ev.keys()))
for k,v in ev.items():
    if isinstance(v,(dict,list)):
        print(' ',k,type(v).__name__, (list(v.keys())[:15] if isinstance(v,dict) else len(v)))
    else:
        print(' ',k,'=',v)
print()
print('== full_88 ==', json.dumps(ev.get('full_88'), ensure_ascii=False))
print('== due_97 ==', json.dumps(ev.get('due_97'), ensure_ascii=False)[:3000])
print('== legacy_90 ==', json.dumps(ev.get('legacy_90'), ensure_ascii=False)[:800])
print()
print('== pools_json coverage_policy ==')
cp = pools.get('coverage_policy') or {}
print(json.dumps({k:v for k,v in cp.items() if k not in ('by_class',)}, ensure_ascii=False)[:4000])
