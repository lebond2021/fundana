import json, sqlite3, hashlib, itertools
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
def eid(p): return hashlib.sha256(json.dumps(p, ensure_ascii=False, sort_keys=True, separators=(',',':')).encode()).hexdigest()[:32]
cid='fb1f4b9a9d294d31010faafceec68d6b'
row = c.execute('select coverage_evidence_json, pools_json from run_context_v2 where context_id=?',(cid,)).fetchone()
ev = json.loads(row['coverage_evidence_json'])
pools = json.loads(row['pools_json'])
print('ev keys', sorted(ev.keys()))
print('ev id', ev.get('evidence_id'), 'pool ev id', (pools.get('coverage_evidence') or {}).get('evidence_id'))
print('same', json.dumps(pools.get('coverage_evidence'),sort_keys=True)==json.dumps(ev,sort_keys=True))
target = ev.get('evidence_id')
drop_sets = [('computed_at',), ('computed_at','evidence_id'), ('computed_at','evidence_id','eligible_nav_date'),
             ('computed_at','evidence_id','status'), ('computed_at','evidence_id','blocked_by'),
             ('computed_at','evidence_id','qualified')]
for d in drop_sets:
    print(d, eid({k:v for k,v in ev.items() if k not in d}) == target)
# variant: computed_at null
v = dict(ev); v['computed_at']=None
print('computed_at none', eid({k:x for k,x in v.items() if k!='evidence_id'})==target)
# variant: eligible_nav_date removed and computed_at null
v2 = {k:x for k,x in ev.items() if k not in ('evidence_id','eligible_nav_date')}; v2['computed_at']=None
print('none+no elig', eid(v2)==target)
print('pool keys', sorted(pools.keys())[:30])
print('status', ev.get('status'), ev.get('qualified'), ev.get('eligible_nav_date'), ev.get('target_nav_date'))
