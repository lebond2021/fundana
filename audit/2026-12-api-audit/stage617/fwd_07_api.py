
import sqlite3, json, urllib.request
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
print('== run_stage since 12-12')
for r in q("""SELECT run_id,seq,stage,status,recorded_at,substr(detail_json,1,400) dj FROM run_stage
  WHERE recorded_at>='2026-12-12T12:00' ORDER BY recorded_at"""):
    print(' ',r['run_id'],r['seq'],r['stage'],r['status'],r['recorded_at'],r['dj'][:260].replace('\n',' '))
def get(p):
    with urllib.request.urlopen('http://127.0.0.1:8091'+p, timeout=120) as f:
        return json.loads(f.read().decode('utf-8'))
for p in ('/api/v1/forward/summary','/api/v1/strategy/evidence'):
    try:
        d=get(p)
        if p.endswith('forward/summary'):
            print('== API forward/summary')
            print(' cohorts',d.get('cohorts'),'matured_formal_observations',d.get('matured_formal_observations'),
                  'evidence_label',d.get('evidence_label'),'distinct_decision_months',d.get('distinct_decision_months'))
            print(' revisions',json.dumps(d.get('revisions'),ensure_ascii=False))
            sc={}
            for r in d.get('rows',[]):
                for k,v in (r.get('status_counts') or {}).items(): sc[k]=sc.get(k,0)+v
            print(' sum(status_counts over rows)',sc)
            print(' sum(revised_observations over rows)',sum(r.get('revised_observations',0) for r in d.get('rows',[])))
            print(' rows',len(d.get('rows',[])),'first row',json.dumps({k:d['rows'][0][k] for k in ('cohort_id','horizon_days','status_counts','revised_observations','formal')},ensure_ascii=False) if d.get('rows') else None)
        else:
            print('== API strategy/evidence')
            print(' keys',list(d.keys()))
            print(' research',json.dumps(d.get('research'),ensure_ascii=False)[:600])
            print(' evidence_label',d.get('evidence_label'),'level',d.get('level'))
    except Exception as e:
        print('ERR',p,repr(e)[:300])
