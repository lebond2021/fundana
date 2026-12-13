
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
for t in ['publication','screen_run','screen_run_coverage_projection','screen_run_input','universe_scope_v2','fund_lifecycle','fund_lifecycle_state','fund_coverage']:
    try:
        cols = [r[1] for r in c.execute('pragma table_info(%s)' % t)]
        n = c.execute('select count(*) from %s' % t).fetchone()[0]
        print(t, 'rows=', n)
        print('  ', cols)
    except Exception as e:
        print(t, 'ERR', e)
