import sqlite3, statistics
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
q = lambda s, *a: list(c.execute(s, a))
rows = q("select delta_abs, delta_rel, status, value_a, value_b from nav_cross_check where field='unit_nav' and delta_abs is not null")
print("unit_nav checks", len(rows))
passes = [r for r in rows if r[2] == "pass"]
mism = [r for r in rows if r[2] == "mismatch"]
rel_only = [r for r in passes if r[0] > 0.001]
print("pass", len(passes), "mismatch", len(mism))
print("pass-by-rel-only (delta>0.001 but rel<=1%%):", len(rel_only), "= %.2f%% of passes" % (100*len(rel_only)/len(passes)))
def qs(v, name):
    v = sorted(v)
    if not v: return
    n = len(v)
    print("  %s n=%d p50=%.6f p90=%.6f p99=%.6f max=%.6f" % (name, n, v[n//2], v[int(n*0.9)], v[int(n*0.99)], v[-1]))
qs([r[0] for r in rel_only], "rel_only delta")
qs([r[0] for r in mism], "mismatch delta")
print("mismatch delta>0.005:", sum(1 for r in mism if r[0] > 0.005), " >0.02:", sum(1 for r in mism if r[0] > 0.02))
print("\nsample mismatches:")
for r in sorted(mism, key=lambda x: -x[0])[:10]:
    print("  delta=%.6f rel=%.5f a=%.4f b=%.4f" % (r[0], r[1] or 0, r[3], r[4]))
print("\nthreshold simulation on same data (OR semantics):")
cands = [(0.001, 0.01), (0.0005, 0.002), (0.0002, 0.001), (0.0001, 0.0005), (0.00005, 0.0002)]
for ab, rl in cands:
    bad = [r for r in rows if not (r[0] <= ab or (r[1] is not None and r[1] <= rl))]
    print("  abs<=%.5f OR rel<=%.4f -> mismatch %d (%.2f%%)" % (ab, rl, len(bad), 100*len(bad)/len(rows)))
