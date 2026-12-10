import sqlite3, collections
con = sqlite3.connect("/app/var/db/fundana.db")
rows = con.execute("""select business_date, fcode, source_a, source_b, value_a, value_b, delta_abs, delta_rel
 from nav_cross_check where field='unit_nav' and delta_abs is not null""").fetchall()
print("rows", len(rows))
def bucket(nav):
    if nav is None: return "na"
    if nav < 1: return "<1"
    if nav < 2: return "1-2"
    if nav < 5: return "2-5"
    return ">=5"
# 1) 只看靠相对容差通过的样本：按源对与 NAV 桶
rel_only = [r for r in rows if r[6] > 0.001 and r[7] <= 0.01]
print("rel-only pass:", len(rel_only))
c = collections.Counter((r[2], r[3]) for r in rel_only)
print(" by pair:", c.most_common(5))
c2 = collections.Counter(bucket(r[5]) for r in rel_only)
print(" by nav bucket:", c2.most_common())
print(" delta p50/p90:", sorted(x[6] for x in rel_only)[len(rel_only)//2], sorted(x[6] for x in rel_only)[int(len(rel_only)*0.9)])
# 2) 三档规则模拟
def tier(d, rel):
    if d <= 0.0005 or (rel <= 0.001 and d <= 0.002): return "pass"
    if d <= 0.002 or (rel <= 0.01 and d <= 0.02): return "review"
    return "fail"
cnt = collections.Counter(tier(r[6], r[7]) for r in rows)
print("\ntier(0.0005|0.1%&0.002 / 0.002|1%&0.02):", cnt.most_common(), "total", len(rows))
# 3) 更严一档
def tier2(d, rel):
    if d <= 0.0002 or (rel <= 0.0005 and d <= 0.001): return "pass"
    if d <= 0.001 or (rel <= 0.005 and d <= 0.005): return "review"
    return "fail"
cnt2 = collections.Counter(tier2(r[6], r[7]) for r in rows)
print("tier2(0.0002|0.05%&0.001 / 0.001|0.5%&0.005):", cnt2.most_common())
# 4) 分桶下的 delta 分布（p50/p90/p99/max）
for b in ("<1","1-2","2-5",">=5"):
    xs = sorted(r[6] for r in rows if bucket(r[5]) == b)
    if not xs: continue
    q = lambda p: xs[min(len(xs)-1, int(len(xs)*p))]
    print("%-4s n=%-6d p50=%.6f p90=%.6f p99=%.6f max=%.4f" % (b, len(xs), q(.5), q(.9), q(.99), xs[-1]))
