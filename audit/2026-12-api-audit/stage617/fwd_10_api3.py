
import json, urllib.request
def get(p):
    with urllib.request.urlopen('http://127.0.0.1:8091'+p, timeout=180) as f:
        return json.loads(f.read().decode('utf-8'))['data']
d=get('/api/v1/forward/summary')
rows=d['rows']
sc={}; rv=0; nr=0
for r in rows:
    for k,v in (r.get('status_counts') or {}).items(): sc[k]=sc.get(k,0)+v
    rv+=r.get('revised_observations',0)
print('cohorts',d['cohorts'],'matured_formal',d['matured_formal_observations'],'months',d['distinct_decision_months'],'rows',len(rows))
print('sum status_counts',sc)
print('sum per-row revised_observations',rv)
print('revisions block',json.dumps(d['revisions'],ensure_ascii=False))
print('row0',json.dumps({k:rows[0][k] for k in ('cohort_id','horizon_days','status_counts','revised_observations','formal','control_style','control_risk')},ensure_ascii=False)[:500])
print('row sample 12-12 cohort',json.dumps([r for r in rows if r['cohort_id'].startswith('20261212T130215')],ensure_ascii=False)[:500])
e=get('/api/v1/strategy/evidence')
print('== evidence research',json.dumps(e['research'],ensure_ascii=False)[:900])
print('== evidence top',json.dumps({k:e[k] for k in e if k not in ('research',)},ensure_ascii=False)[:800])
