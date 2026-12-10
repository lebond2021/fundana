import sqlite3, json
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory = sqlite3.Row
for rid in ('20261204T213226-screen-238bb0','20261208T073224-screen-75f289'):
    r = c.execute("select run_id,business_date,nav_as_of,metric_as_of,universe_count,base_pass_count,formal_count,published_count,status,freshness_json from screen_run where run_id=?", (rid,)).fetchone()
    if not r: print('MISSING', rid); continue
    d = dict(r); fj = json.loads(d.pop('freshness_json') or '{}')
    print('===', rid, d)
    print('  freshness:', json.dumps(fj, ensure_ascii=False)[:1200])
print('=== snapshot stage of 20261208T073001-daily-ab8b5c')
r = c.execute("select detail_json from run_stage where run_id='20261208T073001-daily-ab8b5c' and stage='snapshot'").fetchone()
print((r[0] or '')[:600] if r else 'none')
print('=== nav_backfill of that run')
r = c.execute("select detail_json from run_stage where run_id='20261208T073001-daily-ab8b5c' and stage='nav_backfill'").fetchone()
print((r[0] or '')[:400] if r else 'none')
