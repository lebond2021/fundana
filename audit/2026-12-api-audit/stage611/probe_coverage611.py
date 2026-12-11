
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
ctx = c.execute('SELECT context_id FROM publication ORDER BY generation DESC LIMIT 1').fetchone()[0]
print('ctx', ctx)
print('cols', [r[1] for r in c.execute('PRAGMA table_info(universe_scope_v2)')])
print('pool', [tuple(x) for x in c.execute('SELECT pool, COUNT(*) FROM universe_scope_v2 WHERE context_id=? GROUP BY 1', (ctx,))])
print('lifecycle', [tuple(x) for x in c.execute('SELECT lifecycle_state, COUNT(*) FROM universe_scope_v2 WHERE context_id=? GROUP BY 1', (ctx,))])
print('disclosure', [tuple(x) for x in c.execute('SELECT disclosure_expected, COUNT(*) FROM universe_scope_v2 WHERE context_id=? GROUP BY 1', (ctx,))])
print('due_covered', tuple(c.execute("SELECT COUNT(*), SUM(CASE WHEN nav_on_date IS NOT NULL AND nav_on_date<>'' THEN 1 ELSE 0 END) FROM universe_scope_v2 WHERE context_id=? AND disclosure_expected IN ('due','DUE')", (ctx,)).fetchone()))
print('included_total', c.execute('SELECT COUNT(*) FROM universe_scope_v2 WHERE context_id=? AND included=1', (ctx,)).fetchone()[0])
print('included_nav', c.execute("SELECT COUNT(*) FROM universe_scope_v2 WHERE context_id=? AND included=1 AND nav_on_date IS NOT NULL AND nav_on_date<>''", (ctx,)).fetchone()[0])
