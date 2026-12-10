import sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
q = lambda s, *a: list(c.execute(s, a))
rows = q("select delta_abs, delta_rel, status, value_a, value_b, fcode, business_date from nav_cross_check where field='unit_nav' and delta_abs is not null")
rel_only = [r for r in rows if r[2] == "pass" and r[0] > 0.001]
print("rel-only rows", len(rel_only))
big = [r for r in rel_only if r[0] > 0.005]
print("rel-only with delta>0.005:", len(big), " >0.02:", sum(1 for r in rel_only if r[0] > 0.02))
print("value_b buckets for rel-only:")
import collections
b = collections.Counter()
for r in rel_only:
    v = r[4]
    b["<1" if v < 1 else "1-2" if v < 2 else "2-5" if v < 5 else "5-50" if v < 50 else ">=50"] += 1
print(" ", dict(b))
print("top 8 rel-only by delta:")
for r in sorted(rel_only, key=lambda x: -x[0])[:8]:
    print("  %s %s a=%.4f b=%.4f d=%.6f rel=%.5f" % (r[5], r[6], r[3], r[4], r[0], r[1] or 0))
print("\ncomposite rules (mismatch count over %d):" % len(rows))
def test(name, fn):
    n = sum(1 for r in rows if not fn(r[0], r[1], r[4]))
    print("  %-58s %6d (%.2f%%)" % (name, n, 100*n/len(rows)))
test("current: d<=0.001 OR rel<=1%", lambda d, rel, v: d <= 0.001 or (rel is not None and rel <= 0.01))
test("abs only 0.001", lambda d, rel, v: d <= 0.001)
test("d<=0.001 OR (rel<=0.2% AND d<=0.005)", lambda d, rel, v: d <= 0.001 or (rel is not None and rel <= 0.002 and d <= 0.005))
test("d<=0.0005 OR (rel<=0.1% AND d<=0.003)", lambda d, rel, v: d <= 0.0005 or (rel is not None and rel <= 0.001 and d <= 0.003))
print("\nvalue_a>=50 count:", sum(1 for r in rows if r[3] >= 50), " of ", len(rows))
