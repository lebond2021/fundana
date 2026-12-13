
import json, urllib.request
def get(p):
    with urllib.request.urlopen('http://127.0.0.1:8091'+p, timeout=180) as f:
        return json.loads(f.read().decode('utf-8'))
d=get('/api/v1/forward/summary')
print('== forward/summary cohorts',d.get('cohorts'),'matured_formal',d.get('matured_formal_observations'),'label',d.get('evidence_label'),'months',d.get('distinct_decision_months'))
print(' revisions',json.dumps(d.get('revisions'),ensure_ascii=False))
sc={}; rv=0
for r in d.get('rows',[]):
    for k,v in (r.get('status_counts') or {}).items(): sc[k]=sc.get(k,0)+v
    rv+=r.get('revised_observations',0)
print(' sum status_counts',sc,'sum revised_observations',rv,'rows',len(d.get('rows',[])))
print(' sample row', json.dumps({k:d['rows'][0][k] for k in ('cohort_id','horizon_days','status_counts','revised_observations','formal','control_style')},ensure_ascii=False)[:400])
e=get('/api/v1/strategy/evidence')
print('== strategy/evidence keys',list(e.keys()))
print(' research',json.dumps(e.get('research'),ensure_ascii=False)[:500])
print(' level',e.get('level'),'label',e.get('evidence_label'),'gates',json.dumps(e.get('gates'),ensure_ascii=False)[:400])
