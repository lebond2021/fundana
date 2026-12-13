
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
out={}
for t in ('forward_cohort','forward_member','forward_observation','forward_observation_revision'):
    idx=[dict(r) for r in c.execute(f"PRAGMA index_list('{t}')")]
    cols={}
    for i in idx:
        cols[i['name']]=[r['name'] for r in c.execute(f"PRAGMA index_info('{i['name']}')")]
    out[t]={'sql':c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",(t,)).fetchone()[0],'indexes':{i['name']:{'unique':i['unique'],'origin':i['origin'],'cols':cols[i['name']]} for i in idx}}
print(json.dumps(out,ensure_ascii=False,indent=1))
