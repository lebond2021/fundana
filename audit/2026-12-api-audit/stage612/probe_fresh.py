
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
for rid in ('20261210T231210-screen-c5bc91','20261210T232537-screen-2704af','20261211T073802-screen-2e8975'):
    r=c.execute("SELECT business_date,nav_as_of,metric_as_of,status,universe_count,base_pass_count,formal_count,locked_count,freshness_json,context_id,batch_id FROM screen_run WHERE run_id=?",(rid,)).fetchone()
    d=dict(r); fj=json.loads(d.pop('freshness_json') or '{}')
    print('====',rid)
    print(json.dumps(d,ensure_ascii=False,default=str))
    print('FRESHNESS keys',list(fj.keys()))
    print(json.dumps(fj,ensure_ascii=False,default=str)[:2500])
    print()
