
import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
q = "2026Q3"
rows = list(c.execute("""SELECT fcode, pct_nav, market_value_wan FROM fund_holding_bond
  WHERE report_period=? AND pct_nav>0 AND market_value_wan>0""", (q,)))
from collections import defaultdict
d = defaultdict(list)
for fc, p, mv in rows: d[fc].append((p, mv))
ratio = {}
for fc, v in d.items():
    if len(v) < 3: continue
    imp = [mv/(p/100.0) for p, mv in v]
    imp = [x for x in imp if x > 0]
    if len(imp) >= 3:
        ratio[fc] = max(imp)/min(imp)
def cnt(th): return sum(1 for x in ratio.values() if x > th)
tot = list(c.execute("""SELECT fcode, SUM(pct_nav) s, COUNT(*) n FROM fund_holding_bond
  WHERE report_period=? GROUP BY fcode""", (q,)))
w = [s or 0 for _, s, _ in tot]
out = {"period": q, "funds_with_rows": len(tot), "rows": len(rows),
       "implied_nav_ratio": {"funds": len(ratio), "gt2": cnt(2), "gt5": cnt(5), "gt50": cnt(50),
                             "max": round(max(ratio.values()), 1) if ratio else None},
       "weight_sum": {"gt100": sum(1 for x in w if x > 100), "gt120": sum(1 for x in w if x > 120),
                      "gt200": sum(1 for x in w if x > 200), "max": round(max(w), 2)},
       "single_bond_gt100": c.execute("SELECT COUNT(*) FROM fund_holding_bond WHERE report_period=? AND pct_nav>100", (q,)).fetchone()[0],
       "classes": {k: v for k, v in c.execute("SELECT bond_class, COUNT(*) FROM fund_holding_bond WHERE report_period=? GROUP BY bond_class", (q,))},
       "worst": sorted(ratio.items(), key=lambda kv: -kv[1])[:5]}
print(json.dumps(out, ensure_ascii=False, indent=1))
