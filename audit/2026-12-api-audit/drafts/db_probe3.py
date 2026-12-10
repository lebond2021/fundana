import sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
q = lambda s, *a: list(c.execute(s, a))
def cols(t):
    return [(x[1], x[2]) for x in q("PRAGMA table_info(%s)" % t)]
for t in ("nav_cross_check", "source_state", "fund_nav_revision"):
    print("==", t, cols(t))
print("\nstatus counts:", q("select status, count(*) from nav_cross_check group by 1 order by 2 desc"))
print("fields:", q("select field, count(*) from nav_cross_check group by 1 order by 2 desc"))
print("tolerances:", q("select tolerance, count(*) from nav_cross_check group by 1 order by 2 desc limit 10"))
print("\nsource_state sample:", q("select * from source_state limit 3"))
print("source_state distinct source_id:", q("select source_id, count(*) from source_state group by 1 order by 2 desc limit 20"))
print("\nrevision cols sample:", q("select * from fund_nav_revision limit 2"))
print("\nnav_source counts:", q("select nav_source, count(*) from fund_nav_daily group by 1 order by 2 desc"))
