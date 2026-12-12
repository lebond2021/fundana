import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
print('schema_migration cols', [r[1] for r in c.execute('pragma table_info(schema_migration)')])
rows = list(c.execute('select * from schema_migration order by rowid desc limit 4'))
for r in rows: print(r)
print('count', list(c.execute('select count(*) from schema_migration'))[0][0])
