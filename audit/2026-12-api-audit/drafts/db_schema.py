import sqlite3
con = sqlite3.connect("/app/var/db/fundana.db")
for t in ("fund_nav_daily",):
    print("==", t)
    for r in con.execute("PRAGMA table_info(%s)" % t):
        print("  ", r[1], r[2])
print("== indexes")
for r in con.execute("select name, sql from sqlite_master where type='index' and tbl_name='fund_nav_daily'"):
    print("  ", r[0], r[1])
