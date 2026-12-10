import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
q = lambda s, *a: list(c.execute(s, a))
print("TABLES", len(q("select name from sqlite_master where type='table'")))
for t in ("fund_master", "fund_universe", "fund", "src_pzd_profile"):
    try:
        cols = q("PRAGMA table_info(%s)" % t)
        print("\n==", t, "cols:", [x[1] for x in cols])
        print("rows:", q("select count(*) from %s" % t)[0][0])
    except Exception as e:
        print("\n==", t, "ERR", e)
