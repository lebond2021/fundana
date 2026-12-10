
import sqlite3, json
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory = sqlite3.Row
for rid in ('20261208T073001-daily-ab8b5c','20261207T213002-daily-424c05','20261207T073001-daily-df120a',
            '20261206T213002-daily-dda3f7'):
    print('==', rid)
    for r in c.execute("select seq,stage,status,detail_json from run_stage where run_id=? order by seq", (rid,)):
        d = dict(r); dj = d['detail_json'] or ''
        print('   %2s %-18s %-8s %s' % (d['seq'], d['stage'], d['status'], str(dj)[:260]))
