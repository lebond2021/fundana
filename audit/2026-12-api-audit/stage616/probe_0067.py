import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
names = [r[0] for r in c.execute("select name from sqlite_master where type='table' order by name")]
print('tables', len(names))
for t in ('screen_run_coverage_projection','recovery_point_alias'):
    print(t, t in names)
cols = [r[1] for r in c.execute("pragma table_info(fund)")]
print('fund estab cols', [x for x in cols if x.startswith('estab')])
try:
    print('schema_meta', [r for r in c.execute("select key,value from meta where key like '%schema%'")])
except Exception as e:
    print('meta err', e)
tabs = [r[0] for r in c.execute("select name from sqlite_master where type='table' and name like '%migration%'")]
print('migration tables', tabs)
for t in tabs:
    rows = [r[0] for r in c.execute('select * from "' + t + '"')]
print('applied count', len([r for r in c.execute('select 1 from _migration')])) if '_migration' in tabs else print('no _migration table')
