
import sqlite3, json
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory = sqlite3.Row
print('run cols:', [r[1] for r in c.execute("PRAGMA table_info(run)")])
print('== run 近 12 条 ==')
for r in c.execute("select * from run order by started_at desc limit 12"):
    d = dict(r)
    keep = {k: d[k] for k in d if k in ('run_id','mode','status','started_at','finished_at','notes','pid','host')}
    print(' ', json.dumps(keep, ensure_ascii=False)[:520])
