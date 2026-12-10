import sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
q = lambda s, *a: list(c.execute(s, a))
print("source pairs:", q("select source_a, source_b, count(*) from nav_cross_check group by 1,2 order by 3 desc"))
rows = q("select delta_abs, delta_rel, value_b, fcode, business_date, status from nav_cross_check where field='unit_nav' and delta_abs is not null")
def qtl(v, ps):
    v = sorted(v); n = len(v)
    return {p: v[min(n-1, int(n*p))] for p in ps}
for lo, hi, name in [(0, 1, "NAV<1"), (1, 2, "1<=NAV<2"), (2, 5, "2<=NAV<5"), (5, 1e9, "NAV>=5")]:
    sub = [r[0] for r in rows if lo <= r[2] < hi]
    if not sub: continue
    d = qtl(sub, [0.5, 0.9, 0.99, 0.995, 0.999])
    print("%-12s n=%6d p50=%.6f p90=%.6f p99=%.6f p99.5=%.6f p99.9=%.6f max=%.4f" % (
        name, len(sub), d[0.5], d[0.9], d[0.99], d[0.995], d[0.999], max(sub)))
print("\nrel distribution overall:", qtl([r[1] for r in rows if r[1] is not None], [0.5, 0.9, 0.99, 0.999]))
print("\nmismatch rows with delta>0.5:")
for r in q("select fcode, business_date, value_a, value_b, delta_abs from nav_cross_check where field='unit_nav' and delta_abs>0.5 limit 6"):
    print("  ", r)
print("\ncheck if those funds have acc_nav near value_a:")
for fcode, bd, va, vb, d in q("select fcode, business_date, value_a, value_b, delta_abs from nav_cross_check where field='unit_nav' and delta_abs>0.5 limit 3"):
    print("  ", fcode, bd, q("select unit_nav, acc_nav from fund_nav_daily where fcode=? and nav_date=?", fcode, bd))
