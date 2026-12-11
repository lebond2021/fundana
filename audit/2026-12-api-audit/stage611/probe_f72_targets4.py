
import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
q = "2026Q3"
from collections import defaultdict
d = defaultdict(list)
for fc, p, mv in c.execute("SELECT fcode, pct_nav, market_value_wan FROM fund_holding_bond WHERE report_period=? AND pct_nav>0 AND market_value_wan>0", (q,)):
    d[fc].append((p, mv))
bad = set()
for fc, v in d.items():
    if len(v) < 3: continue
    imp = [mv/(p/100.0) for p, mv in v]
    if len(imp) >= 3 and max(imp)/min(imp) > 2: bad.add(fc)
for fc, in c.execute("SELECT DISTINCT fcode FROM fund_holding_bond WHERE report_period=? AND pct_nav>100", (q,)):
    bad.add(fc)
done = set(json.load(open("/app/var/f72_targets.json", encoding="utf-8"))["targets"])
todo = sorted(bad - done)
json.dump({"criterion": "implied_nav_ratio>2 or single_bond_pct_nav>100", "period": q,
           "bad": len(bad), "already": len(bad & done), "targets": todo},
          open("/app/var/f72_targets2.json", "w", encoding="utf-8"), ensure_ascii=False)
print(json.dumps({"bad": len(bad), "done": len(bad & done), "todo": len(todo)}))
