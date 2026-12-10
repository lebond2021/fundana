import sqlite3, collections
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
q = lambda s, *a: list(c.execute(s, a))
def qtl(v, ps):
    v = sorted(v); n = len(v)
    return {p: v[min(n-1, int(n*p))] for p in ps} if n else {}
for pair in [("em_status_snapshot", "em_nav_snapshot"), ("em_pzd", "dj_nav"), ("em_pzd", "em_lsjz")]:
    rows = q("select delta_abs, delta_rel, value_b, status from nav_cross_check where field='unit_nav' and source_a=? and source_b=?", *pair)
    d = [r[0] for r in rows]
    st = collections.Counter(r[3] for r in rows)
    print("==", pair, "n=", len(rows), dict(st))
    if d:
        s = qtl(d, [0.5, 0.9, 0.99, 0.995, 0.999])
        print("   delta p50=%.6f p90=%.6f p99=%.6f p99.5=%.6f p99.9=%.6f max=%.4f" % (s[0.5], s[0.9], s[0.99], s[0.995], s[0.999], max(d)))
    print("   delta>0.001:", sum(1 for x in d if x > 0.001), " >0.005:", sum(1 for x in d if x > 0.005))
print("\nem_pzd vs dj_nav: rows with delta>0.001 by month:")
rows = q("select business_date, delta_abs from nav_cross_check where field='unit_nav' and source_a='em_pzd' and source_b='dj_nav' and delta_abs>0.001")
m = collections.Counter(r[0][:7] for r in rows)
print(" ", dict(sorted(m.items())))
print("\nrevision events by month:", dict(sorted(collections.Counter(r[0][:7] for r in q("select detected_at from fund_nav_revision")).items())))
print("revision source:", q("select source, count(*) from fund_nav_revision group by 1"))
