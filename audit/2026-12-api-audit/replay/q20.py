import sqlite3, json
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory = sqlite3.Row
print('schema_max', c.execute("select version from schema_migration order by version desc limit 1").fetchone()[0])
for t in ('run_context','universe_scope'):
    print(t, 'exists', c.execute("select count(*) from sqlite_master where type='table' and name=?", (t,)).fetchone()[0])
cols = [r['name'] for r in c.execute("PRAGMA table_info(nav_cross_check)")]
print('nav_cross_check new cols', [x for x in cols if x in ('pair_kind','basis','date_a','date_b')])
print('gen', c.execute("select generation, publication_id, nav_as_of from publication order by generation desc limit 2").fetchall() and [dict(r) for r in c.execute("select generation, nav_as_of, created_at from publication order by generation desc limit 2")])
