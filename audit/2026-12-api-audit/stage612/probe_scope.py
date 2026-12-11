
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
ctx='fa94fec445ca93e832e239f00a77bf48'
print(c.execute("SELECT disclosure_expected, count(*) FROM universe_scope_v2 WHERE context_id=? GROUP BY 1",(ctx,)).fetchall())
for row in c.execute("SELECT pool, lifecycle_state, disclosure_expected, count(*) n FROM universe_scope_v2 WHERE context_id=? GROUP BY 1,2,3 ORDER BY n DESC",(ctx,)):
    print(tuple(row))
print('included', c.execute("SELECT included,count(*) FROM universe_scope_v2 WHERE context_id=? GROUP BY 1",(ctx,)).fetchall())
