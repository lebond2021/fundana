import sqlite3
con = sqlite3.connect("/app/var/db/fundana.db")
print("== fund_metric end_date distribution ==")
for r in con.execute("select end_date, count(*) from fund_metric group by 1 order by 2 desc limit 6"):
    print("  ", r)
print("\n== screen_decision for today's run ==")
for r in con.execute("select layer_reached, passed, count(*) from screen_decision where run_id='20261208T073224-screen-75f289' group by 1,2 order by 3 desc limit 10"):
    print("  ", r)
print("\n== top reason codes ==")
for r in con.execute("select reason_codes_json, count(*) c from screen_decision where run_id='20261208T073224-screen-75f289' group by 1 order by c desc limit 8"):
    print("  ", r)
