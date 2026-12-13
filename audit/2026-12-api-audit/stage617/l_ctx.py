
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
for t in ['run_context','run_context_v2','publication_assessment','publication_gate']:
    cols=[r[1] for r in c.execute('pragma table_info(%s)'%t)]
    n=c.execute('select count(*) from %s'%t).fetchone()[0]
    print(t,n,cols)
print()
CTX='0b52fa3767a4f30ace88b1caea24aaae'
for t in ['run_context_v2','run_context']:
    try:
        r=c.execute('select * from %s where context_id=?'%t,(CTX,)).fetchone()
        if r:
            d=dict(r)
            print('==',t,'keys',list(d.keys()))
            for k,v in d.items():
                s=str(v)
                print('  ',k,'=',s[:300])
    except Exception as e:
        print(t,'ERR',e)
