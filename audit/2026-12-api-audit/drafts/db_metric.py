import sqlite3
con = sqlite3.connect("/app/var/db/fundana.db")
print("== tables like metric ==")
for r in con.execute("select name from sqlite_master where type='table' and name like '%metric%'"):
    print("  ", r[0])
for t in ("fund_metric",):
    cols = [c[1] for c in con.execute("PRAGMA table_info(%s)" % t)]
    print("==", t, cols[:14])
    for r in con.execute("select as_of, count(*) from %s group by 1 order by 1 desc limit 6" % t):
        print("  ", r)
print("\n== screen_decision layers for today's run ==")
for r in con.execute("select layer_reached, passed, count(*) from screen_decision where run_id='20261208T073224-screen-75f289' group by 1,2 order by 3 desc limit 10"):
    print("  ", r)
print("\n== reason codes top ==")
for r in con.execute("select reason_codes_json, count(*) c from screen_decision where run_id='20261208T073224-screen-75f289' group by 1 order by c desc limit 8"):
    print("  ", r)
