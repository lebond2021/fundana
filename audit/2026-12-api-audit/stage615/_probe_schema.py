
import sqlite3, json
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
def cols(t):
    return [r[1] for r in c.execute("PRAGMA table_info(%s)"%t)]
for t in ('run','run_context','run_context_v2','universe_scope','universe_scope_v2','screen_run','fund_coverage','nav_gap_queue','raw_evidence_gap'):
    print('==',t, cols(t))
print('--- recent runs ---')
for r in c.execute("SELECT * FROM run ORDER BY rowid DESC LIMIT 12"):
    d=dict(r)
    print({k:d[k] for k in list(d)[:14]})
