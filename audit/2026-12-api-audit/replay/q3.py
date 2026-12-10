import sqlite3, json, collections
c=sqlite3.connect('/app/var/db/fundana.db'); c.row_factory=sqlite3.Row
rid="20261208T120032-screen-a5fe60"
cnt=collections.Counter(); passed=collections.Counter()
for row in c.execute("select layer_reached,passed,reason_codes_json from screen_decision where run_id=?",(rid,)):
    passed[row['passed']]+=1
    for code in json.loads(row['reason_codes_json'] or '[]'):
        cnt[code]+=1
print('passed counts', dict(passed))
print('--- top reasons')
for k,v in cnt.most_common(20): print(v,k)
# compare with 12-04 run
rid2="20261204T213226-screen-238bb0"
cnt2=collections.Counter()
for row in c.execute("select reason_codes_json from screen_decision where run_id=?",(rid2,)):
    for code in json.loads(row['reason_codes_json'] or '[]'): cnt2[code]+=1
print('--- 12-04 run top reasons')
for k,v in cnt2.most_common(12): print(v,k)
