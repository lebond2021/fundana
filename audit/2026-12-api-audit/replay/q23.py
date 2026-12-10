import sqlite3, json
c=sqlite3.connect('/app/var/db/fundana.db'); c.row_factory=sqlite3.Row
cols=[r['name'] for r in c.execute("PRAGMA table_info(screen_decision)")]
print('decision cols', cols)
sr=c.execute("select run_id,freshness_json from screen_run order by created_at desc limit 1").fetchone()
fr=json.loads(sr['freshness_json'])
print('top-level freshness keys', list(fr.keys()))
print('universe_source', fr.get('universe_source'), 'frozen', fr.get('frozen_as_of'))
reason_col=[x for x in cols if 'reason' in x]
print('reason cols', reason_col)
if reason_col:
    col=reason_col[0]
    rows=c.execute(f"select {col}, count(*) n from screen_decision where run_id=? group by 1 order by n desc limit 6", (sr['run_id'],)).fetchall()
    print('top reasons', [(r[0], r[1]) for r in rows])
print('lookahead any', c.execute("select count(*) from screen_decision where run_id=? and json_extract(reasons_json,'$') like '%metric_lookahead%'", (sr['run_id'],)).fetchone()[0] if 'reasons_json' in cols else 'n/a')
