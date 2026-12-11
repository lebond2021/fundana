
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
for rid in ('20261210T231210-screen-c5bc91','20261210T232537-screen-2704af','20261211T073802-screen-2e8975'):
    r=c.execute("SELECT checks_json FROM publication_gate WHERE run_id=?",(rid,)).fetchone()
    ch=json.loads(r['checks_json'])
    print('====',rid,'checks',len(ch))
    for x in ch:
        code=x.get('code','')
        if any(k in code for k in ('cover','date','fresh','stale','universe','due','pool')):
            print(' ',code,x.get('severity'),x.get('status'),'|',str(x.get('detail'))[:160],'|',json.dumps(x.get('evidence'),ensure_ascii=False)[:300])
