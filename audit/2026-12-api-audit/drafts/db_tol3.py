import sqlite3, collections
con = sqlite3.connect("/app/var/db/fundana.db")
rows = con.execute("""select business_date, fcode, value_a, value_b, delta_abs, delta_rel, checked_at
 from nav_cross_check where field='unit_nav' and source_a='em_status_snapshot' and source_b='em_nav_snapshot'
 and delta_abs > 0.001 and delta_rel <= 0.01 order by business_date desc limit 8""").fetchall()
for r in rows: print(r)
print("\n-- delta histogram (rel-only, this pair) --")
h = collections.Counter()
for (d,) in con.execute("""select delta_abs from nav_cross_check where field='unit_nav'
 and source_a='em_status_snapshot' and source_b='em_nav_snapshot' and delta_abs > 0.001 and delta_rel <= 0.01"""):
    h[round(d, 3)] += 1
for k, v in sorted(h.items(), key=lambda x: -x[1])[:10]: print("  delta=%s n=%d" % (k, v))
print("\n-- per-fund consistency: same fund multiple dates same delta? --")
q = con.execute("""select fcode, count(*) n, count(distinct round(delta_abs,4)) nd from nav_cross_check
 where field='unit_nav' and source_a='em_status_snapshot' and source_b='em_nav_snapshot'
 and delta_abs > 0.001 and delta_rel <= 0.01 group by fcode order by n desc limit 5""").fetchall()
for r in q: print("  ", r)
