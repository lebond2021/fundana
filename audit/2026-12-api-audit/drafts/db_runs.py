import sqlite3, json
con = sqlite3.connect("/app/var/db/fundana.db")
con.row_factory = sqlite3.Row
print("== tables with run ==")
for r in con.execute("select name from sqlite_master where type='table' and (name like '%run%' or name like '%publish%')"):
    print("  ", r[0])
for t in ("daily_run", "screen_run", "publication"):
    try:
        cols = [c[1] for c in con.execute("PRAGMA table_info(%s)" % t)]
        print("\n==", t, cols)
        for r in con.execute("select * from %s order by rowid desc limit 4" % t):
            d = dict(r)
            print("  ", {k: d[k] for k in list(d)[:12]})
    except Exception as e:
        print("  err", e)
