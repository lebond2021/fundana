import sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)
for (n,) in c.execute("select name from sqlite_master where type='table' and (name like '%hold%' or name like '%bond%' or name like '%fund%')"):
    print(n, [r[1] for r in c.execute(f"pragma table_info({n})")][:14])
