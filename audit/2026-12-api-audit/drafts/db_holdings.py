import sqlite3
con = sqlite3.connect("/app/var/db/fundana.db")
names = [r[0] for r in con.execute("select name from sqlite_master where type='table' order by 1")]
print("tables(%d):" % len(names))
print(", ".join(names))
kw = ("hold","bond","duration","rating","credit","index","curve","position","asset","stock","industry","manager","scale","share")
print("\n-- candidates --")
for n in names:
    if any(k in n.lower() for k in kw):
        try:
            c = con.execute("select count(*) from %s" % n).fetchone()[0]
        except Exception as e:
            c = "ERR"
        cols = [x[1] for x in con.execute("PRAGMA table_info(%s)" % n)]
        print("%-28s rows=%-9s cols=%s" % (n, c, ",".join(cols[:12])))
