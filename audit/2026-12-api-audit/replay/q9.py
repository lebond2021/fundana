import sqlite3, json
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory = sqlite3.Row
print('run_stage cols:', [r[1] for r in c.execute("pragma table_info(run_stage)")])
for rid in ('20261207T213002-daily-424c05','20261204T213226-daily-0c2a1c'):
    print('===', rid)
    for r in c.execute("select seq,stage,status,detail_json from run_stage where run_id=? order by seq", (rid,)):
        d = dict(r)
        det = (d['detail_json'] or '')[:300]
        print(d['seq'], d['stage'], d['status'], det)
