
import sqlite3, json, datetime
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
cid='9e1bf771e70f5d8d77fdee306db2986c'
print('dow 2026-12-11 =', datetime.date(2026,12,11).strftime('%A'))
print('rows universe_scope_v2:', c.execute("SELECT COUNT(*) FROM universe_scope_v2 WHERE context_id=?", (cid,)).fetchone()[0])
print('-- pool x included --')
for r in c.execute("SELECT pool, included, COUNT(*) n FROM universe_scope_v2 WHERE context_id=? GROUP BY 1,2 ORDER BY 3 DESC", (cid,)):
    print(dict(r))
print('-- reason --')
for r in c.execute("SELECT reason, included, COUNT(*) n FROM universe_scope_v2 WHERE context_id=? GROUP BY 1,2 ORDER BY 3 DESC LIMIT 40", (cid,)):
    print(dict(r))
print('-- lifecycle_state --')
for r in c.execute("SELECT lifecycle_state, COUNT(*) n FROM universe_scope_v2 WHERE context_id=? GROUP BY 1 ORDER BY 2 DESC", (cid,)):
    print(dict(r))
print('-- disclosure_expected --')
for r in c.execute("SELECT disclosure_expected, COUNT(*) n FROM universe_scope_v2 WHERE context_id=? GROUP BY 1 ORDER BY 2 DESC", (cid,)):
    print(dict(r))
print('-- sample rows --')
for r in c.execute("SELECT * FROM universe_scope_v2 WHERE context_id=? LIMIT 5", (cid,)):
    print(dict(r))
