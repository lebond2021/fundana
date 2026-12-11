
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
ctxs={'gen98':'62e958de536df62c5e8fb566743f2632','gen99':'6c70ba020251bbfb2a43aed646a161bf','gen100':'fa94fec445ca93e832e239f00a77bf48'}
for g,ctx in ctxs.items():
    r=c.execute("SELECT * FROM run_context_v2 WHERE context_id=?",(ctx,)).fetchone()
    print('====',g,ctx,'====')
    if not r: print('MISSING'); continue
    d=dict(r); pj=json.loads(d.pop('pools_json') or '{}')
    print(json.dumps({k:d[k] for k in d}, ensure_ascii=False, default=str)[:900])
    print('POOLS_KEYS', list(pj.keys()))
    for k,v in pj.items():
        if isinstance(v,dict):
            print(' ',k,'dict keys:',list(v.keys())[:14])
        elif isinstance(v,list):
            print(' ',k,'list len',len(v),'sample',json.dumps(v[:2],ensure_ascii=False)[:200])
        else:
            print(' ',k,'=',str(v)[:100])
