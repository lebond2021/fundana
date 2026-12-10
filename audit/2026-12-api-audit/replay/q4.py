import sqlite3, json, collections
c=sqlite3.connect('/app/var/db/fundana.db'); c.row_factory=sqlite3.Row
r2="20261204T213226-screen-238bb0"; r1="20261208T120032-screen-a5fe60"
p2=collections.Counter(); p1=collections.Counter()
for row in c.execute("select passed,layer_reached,count(*) n from screen_decision where run_id=? group by passed,layer_reached",(r2,)):
    print('12-04', row['passed'], row['layer_reached'], row['n'])
print('--- picks 12-04')
for row in c.execute("select board,count(*) n from screen_pick where run_id=? group by board",(r2,)): print(dict(row))
print('--- 12-04 formal funds and their replay decision')
codes=[x['fcode'] for x in c.execute("select fcode from screen_pick where run_id=?",(r2,))]
print('picked total', len(codes))
missing=0
for code in codes[:400]:
    row=c.execute("select passed,reason_codes_json,layer_reached from screen_decision where run_id=? and fcode=?",(r1,code)).fetchone()
    if row is None:
        missing+=1; continue
    if not row['passed']:
        print(code, row['layer_reached'], (row['reason_codes_json'] or '')[:120])
print('not in replay run:', missing)
