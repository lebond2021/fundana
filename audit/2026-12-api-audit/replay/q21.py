import sqlite3
c=sqlite3.connect('/app/var/db/fundana.db'); c.row_factory=sqlite3.Row
print([r['name'] for r in c.execute("PRAGMA table_info(run)")])
for x in c.execute("select * from run order by rowid desc limit 2"):
    d=dict(x); print({k:str(v)[:60] for k,v in d.items()})
