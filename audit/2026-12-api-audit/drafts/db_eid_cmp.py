import sqlite3
con = sqlite3.connect("/app/var/db/fundana.db")
codes = ["000003","000005","000015","000074","000084","000606","000198","110022","000087","000400","000798","165809"]
q = """select fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source, revision_no
from fund_nav_daily where fcode in (%s) and nav_date >= '2026-11-28' order by fcode, nav_date desc""" % ",".join("?"*len(codes))
rows = con.execute(q, codes).fetchall()
cur = None
for r in rows:
    if r[0] != cur:
        cur = r[0]; print("\n== %s ==" % cur)
    print("  %s unit=%s acc=%s g=%s src=%s rev=%s" % (r[1], r[2], r[3], r[4], r[5], r[6]))
print("\n== daily row counts ==")
for d in ("2026-12-03","2026-12-04","2026-12-07","2026-12-08"):
    n = con.execute("select count(*), count(distinct nav_source) from fund_nav_daily where nav_date=?", (d,)).fetchone()
    print("  %s rows=%d sources=%d" % (d, n[0], n[1]))
print("\n== nav_source totals ==")
for r in con.execute("select nav_source, count(*) from fund_nav_daily group by nav_source"):
    print("  ", r)
