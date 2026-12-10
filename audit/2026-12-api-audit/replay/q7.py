import sqlite3, json
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory = sqlite3.Row
print('schema_max', c.execute("select max(version) from schema_migration").fetchone()[0])
for r in c.execute("select run_id,status,started_at,finished_at,notes from run where run_id like '%-daily-%' order by started_at desc limit 4"):
    print(dict(r))
print('--- publication')
for r in c.execute("select generation,publication_id,business_date,status,created_at,committed_at from publication order by generation desc limit 3"):
    print(dict(r))
print('--- screen_run latest')
for r in c.execute("select run_id,business_date,nav_as_of,metric_as_of,universe_count,base_pass_count,formal_count,published_count,status from screen_run order by created_at desc limit 3"):
    print(dict(r))
