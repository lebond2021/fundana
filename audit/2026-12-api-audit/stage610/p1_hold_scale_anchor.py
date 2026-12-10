# -*- coding: utf-8 -*-
"""P1-1 用资产规模独立锚定持仓占比：pct_nav 应≈ market_value / asset_scale。"""
import json, sqlite3
from collections import defaultdict
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
PERIOD = "2026Q3"
scale = {r["fcode"]: r["asset_scale_billion"] for r in conn.execute(
    "SELECT fcode, asset_scale_billion FROM fund_scale_history WHERE report_period=?", (PERIOD,))}
rows = conn.execute("""SELECT fcode, bond_code, bond_name, pct_nav, market_value_wan
                        FROM fund_holding_bond WHERE report_period=? AND pct_nav>0""", (PERIOD,)).fetchall()
by = defaultdict(list)
for r in rows: by[r["fcode"]].append(r)
stat = {"funds_holding": len(by), "funds_with_q3_scale": sum(1 for f in by if scale.get(f)),
        "funds_scored": 0, "rows": 0, "rows_off": 0, "funds_with_off_row": 0,
        "sum_pct_gt_110": 0, "sum_pct_gt_130": 0, "implied_sum_median": None}
sums = []
worst = []
for fcode, items in by.items():
    sc = scale.get(fcode)
    if not sc or sc <= 0: continue
    nav_wan = sc * 10000.0
    stat["funds_scored"] += 1
    off = 0
    tot_rep = 0.0
    for r in items:
        stat["rows"] += 1
        tot_rep += r["pct_nav"]
        imp = r["market_value_wan"] / nav_wan * 100.0 if r["market_value_wan"] else None
        if imp is None: continue
        if r["pct_nav"] > 1.0 and (imp <= 0 or abs(imp - r["pct_nav"]) / r["pct_nav"] > 0.5):
            off += 1
            stat["rows_off"] += 1
    if off:
        stat["funds_with_off_row"] += 1
        if len(worst) < 8:
            worst.append({"fcode": fcode, "scale_yi": round(sc, 2), "rows": len(items), "rows_off": off,
                          "sum_pct_reported": round(tot_rep, 2)})
    sums.append(tot_rep)
    if tot_rep > 110: stat["sum_pct_gt_110"] += 1
    if tot_rep > 130: stat["sum_pct_gt_130"] += 1
if sums: stat["implied_sum_median"] = round(sorted(sums)[len(sums)//2], 2)
stat["examples"] = worst
print(json.dumps(stat, ensure_ascii=False, indent=1))