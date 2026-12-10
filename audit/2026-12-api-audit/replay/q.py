import sqlite3
c=sqlite3.connect('/app/var/db/fundana.db'); c.row_factory=sqlite3.Row
rid="20261208T120032-screen-a5fe60"
r=c.execute("select * from screen_run where run_id=?",(rid,)).fetchone()
for k in r.keys():
    v=r[k]
    if k in ('freshness_json','board_trim_json'): v=(v or '')[:700]
    print(k,'=',v)
print('--- reasons')
for row in c.execute("select reason_codes,count(*) n from screen_decision where run_id=? group by reason_codes order by n desc limit 15",(rid,)):
    print(row['n'], (row['reason_codes'] or '')[:200])
print('--- picks')
for row in c.execute("select board,count(*) n from screen_pick where run_id=? group by board",(rid,)):
    print(dict(row))
