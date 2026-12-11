import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); c.row_factory = sqlite3.Row
print([r[1] for r in c.execute("PRAGMA table_info(run_context_v2)")])
rid = '20261211T073000-daily-62d1fd'
r = c.execute("SELECT * FROM run_context_v2 WHERE run_id=?", (rid,)).fetchone()
if r:
    d = dict(r)
    for k, v in d.items():
        s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        if s and len(s) > 1200: s = s[:1200] + '...'
        print('==', k, '=>', s)
