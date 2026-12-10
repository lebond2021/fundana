import sqlite3
con = sqlite3.connect("/app/var/db/fundana.db")
for t in ("fund",):
    print("==", t)
    for r in con.execute("PRAGMA table_info(%s)" % t):
        print("  ", r[1], r[2])
