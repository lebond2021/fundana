
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
def q(sql,a=()): return [dict(r) for r in c.execute(sql,a)]
print('--- current ctx coverage evidence')
r=q("select context_id,universe_size,covered_on_as_of,coverage_pct,screening_size,monitor_size,unknown_lifecycle,pending_size,stale_size,latest_observed_date,coverage_evidence_json from run_context_v2 where context_id='9ec61966c473f7ebc7192d269c5f2f62'")
if r:
    row=r[0]; ev=json.loads(row.pop('coverage_evidence_json') or '{}')
    print(json.dumps(row,ensure_ascii=False))
    print('full', json.dumps(ev.get('full_88'),ensure_ascii=False))
    print('due', json.dumps(ev.get('due_97'),ensure_ascii=False))
    print('by_class', json.dumps(ev.get('due_97',{}).get('by_class'),ensure_ascii=False))
    print('params', json.dumps(ev.get('params'),ensure_ascii=False))
print('--- jbgk detail for 8 unknown + 7 phantom')
for k in ['006922','027265','027266','028987','028988','029492','029493','960034','005471','005792','021487','021834','022828','022872','026026','960040']:
    jb=q("select business_date,estab_date,full_name from src_jbgk_profile where code=? order by business_date desc",(k,))
    print(k, json.dumps(jb,ensure_ascii=False))
