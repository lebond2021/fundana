
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print('publication_gate cols',[x[1] for x in c.execute("PRAGMA table_info(publication_gate)")])
print('publication_attempt cols',[x[1] for x in c.execute("PRAGMA table_info(publication_attempt)")])
print('publication_recovery cols',[x[1] for x in c.execute("PRAGMA table_info(publication_recovery)")])
print('screen_run cols',[x[1] for x in c.execute("PRAGMA table_info(screen_run)")])
print('daily_lock cols',[x[1] for x in c.execute("PRAGMA table_info(daily_lock)")])
print('--- gate rows for 3 runs ---')
for rid in ('20261210T231210-screen-c5bc91','20261210T232537-screen-2704af','20261211T073802-screen-2e8975'):
    for row in c.execute("SELECT * FROM publication_gate WHERE run_id=? ORDER BY rowid",(rid,)):
        d=dict(row)
        for k in list(d):
            if isinstance(d[k],str) and len(d[k])>500: d[k]=d[k][:400]+'...(%d)'%len(d[k])
        print(json.dumps(d,ensure_ascii=False,default=str)[:1200])
    print('  --')
