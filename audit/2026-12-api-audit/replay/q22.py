import sqlite3, json
c=sqlite3.connect('/app/var/db/fundana.db'); c.row_factory=sqlite3.Row
sr=c.execute("select run_id,nav_as_of,metric_as_of,universe_count,base_pass_count,formal_count,published_count,status,freshness_json from screen_run order by created_at desc limit 1").fetchone() if True else None
row = dict(sr); fr=json.loads(row.pop('freshness_json') or '{}')
print({k:row[k] for k in ('run_id','nav_as_of','metric_as_of','universe_count','base_pass_count','formal_count','published_count','status')})
print('fresh status', fr.get('status'), 'universe_source', fr.get('nav',{}).get('universe_source'), 'frozen', fr.get('frozen_as_of'), 'as_of_frozen', fr.get('nav',{}).get('as_of_frozen'))
print('metric', {k:fr.get('metric',{}).get(k) for k in ('metric_as_of','current_pct','lookahead_rows')})
print('warnings', fr.get('warnings'))
print('rc', dict(c.execute("select * from run_context order by created_at desc limit 1").fetchone()))
print('lookahead decisions', c.execute("select count(*) from screen_decision where run_id=? and primary_reason='metric_lookahead'", (row['run_id'],)).fetchone()[0])
print('pub', [dict(x) for x in c.execute("select generation,publication_id,nav_as_of,created_at from publication order by generation desc limit 2")])
print('attempt', [dict(x) for x in c.execute("select status,started_at,finished_at from publication_attempt order by rowid desc limit 1")])
