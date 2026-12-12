
import sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)
names=[r[0] for r in c.execute("select name from sqlite_master where type='table' order by name")]
print(len(names))
print([n for n in names if 'fund' in n or 'note' in n or 'audit' in n or 'evidence' in n])
