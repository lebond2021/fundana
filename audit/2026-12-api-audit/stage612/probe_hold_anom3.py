
# -*- coding: utf-8 -*-
"""持仓异常取证：隐含 NAV 比值>2 与单券权重>100%（只读）。"""
import sqlite3, statistics as st, json, datetime
from collections import defaultdict, Counter
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
rows = [dict(r) for r in c.execute(
    "SELECT fcode,report_period,bond_code,pct_nav,market_value_wan FROM fund_holding_bond "
    "WHERE pct_nav IS NOT NULL AND pct_nav>0 AND market_value_wan IS NOT NULL")]
byfp = defaultdict(list)
for r in rows: byfp[(r["fcode"], r["report_period"])].append(r)
out = []
for (f, p), v in byfp.items():
    imps = [r["market_value_wan"] / r["pct_nav"] * 100 for r in v]
    med = st.median(imps)
    if med <= 0: continue
    for r, imp in zip(v, imps):
        if imp / med > 2:
            out.append({"fcode": f, "report_period": p, "bond_code": r["bond_code"],
                        "pct_nav": round(r["pct_nav"], 4), "implied_nav_wan": round(imp, 2),
                        "median_implied_nav_wan": round(med, 2), "ratio": round(imp / med, 3)})
out.sort(key=lambda x: -x["ratio"])
w100 = [{"fcode": r["fcode"], "report_period": r["report_period"], "bond_code": r["bond_code"],
         "bond_name": r["bond_name"], "pct_nav": r["pct_nav"], "market_value_wan": r["market_value_wan"]}
        for r in c.execute("SELECT fcode,report_period,bond_code,bond_name,pct_nav,market_value_wan "
                           "FROM fund_holding_bond WHERE pct_nav>100 ORDER BY pct_nav DESC")]
res = {"generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
       "git_sha": "fcd9d19", "source": "production-readonly",
       "scanned_rows": len(rows), "fund_periods": len(byfp),
       "implied_nav_ratio_gt2": {"n_rows": len(out),
                                 "n_fund_periods": len({(o["fcode"], o["report_period"]) for o in out}),
                                 "by_period": dict(Counter(o["report_period"] for o in out)),
                                 "rows": out},
       "weight_gt100": {"n_rows": len(w100),
                        "by_period": dict(Counter(r["report_period"] for r in w100)),
                        "q3_2026": [r for r in w100 if r["report_period"] == "2026Q3"],
                        "all": w100[:40]}}
print(json.dumps(res, ensure_ascii=False, indent=1))
