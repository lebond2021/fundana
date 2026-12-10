import sqlite3, json
c=sqlite3.connect('/app/var/db/fundana.db'); c.row_factory=sqlite3.Row
print([r[1] for r in c.execute("pragma table_info(screen_decision)")])
rid="20261208T120032-screen-a5fe60"
print('--- decision sample')
for row in c.execute("select * from screen_decision where run_id=? limit 2",(rid,)):
    print({k:row[k] for k in row.keys()})
