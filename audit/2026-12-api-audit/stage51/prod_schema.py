import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
out = {}
for t in ('schema_migration','run','screen_run','publication','publication_attempt','run_context','universe_scope','nav_cross_check','fund_metric','fund_nav_daily'):
    try:
        out[t] = [r[1] for r in c.execute("PRAGMA table_info(%s)" % t)]
    except Exception as e:
        out[t] = 'ERR %s' % e
out['schema_rows'] = [dict(r) for r in c.execute("select * from schema_migration order by rowid desc limit 3")]
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
