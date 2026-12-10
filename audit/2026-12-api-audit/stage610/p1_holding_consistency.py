# -*- coding: utf-8 -*-
"""P1-1 持仓 pct_nav 一致性核验：用 market_value_wan / pct_nav 反推隐含净值，识别行级解析错误。"""
import json, statistics as st, sqlite3
from collections import defaultdict

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
PERIOD = "2026Q3"
rows = conn.execute("""SELECT fcode, bond_code, bond_name, pct_nav, market_value_wan
                        FROM fund_holding_bond WHERE report_period=? AND pct_nav IS NOT NULL AND pct_nav>0""",
                    (PERIOD,)).fetchall()
by = defaultdict(list)
for r in rows:
    by[r["fcode"]].append(r)

out = {"period": PERIOD, "funds_total": len(by), "rows": len(rows)}
stats = {"funds_checked": 0, "funds_with_bad_row": 0, "bad_rows": 0, "rows_checked": 0,
         "raw_top1_ge20": 0, "clean_top1_ge20": 0, "flip_top1_ge20": 0,
         "mv_missing_rows": 0}
examples = []
clean_conc = {}

for fcode, items in by.items():
    usable = [r for r in items if r["market_value_wan"] and r["market_value_wan"] > 0]
    if len(usable) < 3:
        continue
    stats["funds_checked"] += 1
    stats["rows_checked"] += len(usable)
    stats["mv_missing_rows"] += len(items) - len(usable)
    implied = [r["market_value_wan"] / (r["pct_nav"] / 100.0) for r in usable]
    med = st.median(implied)
    if med <= 0:
        continue
    good, bad = [], []
    for r, imp in zip(usable, implied):
        ratio = imp / med
        if ratio < 0.2 or ratio > 5.0:
            bad.append((r, ratio))
            stats["bad_rows"] += 1
        else:
            good.append((r, imp))
    if bad:
        stats["funds_with_bad_row"] += 1
        if len(examples) < 8:
            examples.append({
                "fcode": fcode, "n_rows": len(usable), "n_bad": len(bad),
                "implied_nav_median_yi": round(med / 1e4, 2),
                "bad": [{"bond": b[0]["bond_name"], "pct_nav": b[0]["pct_nav"],
                         "mv_wan": b[0]["market_value_wan"], "implied_yi": round(b[1] / 1e4, 2),
                         "ratio": round(b[1], 3)} for b in bad[:3]]})
    # 清洗后用 mv / 中位隐含净值 重算每只券的真实占净值比
    pcts_raw = sorted((r["pct_nav"] for r in usable), reverse=True)
    pcts_clean = sorted((r["market_value_wan"] / med * 100.0 for r in usable), reverse=True)
    raw_top1 = pcts_raw[0]
    clean_top1 = pcts_clean[0]
    if raw_top1 >= 20:
        stats["raw_top1_ge20"] += 1
    if clean_top1 >= 20:
        stats["clean_top1_ge20"] += 1
    if (raw_top1 >= 20) != (clean_top1 >= 20):
        stats["flip_top1_ge20"] += 1
    clean_conc[fcode] = {"raw_top1": round(raw_top1, 2), "clean_top1": round(clean_top1, 2),
                         "clean_top10": round(sum(pcts_clean[:10]), 2),
                         "clean_sum": round(sum(pcts_clean), 2), "n": len(usable)}

out["stats"] = stats
out["examples"] = examples
top_clean = sorted(clean_conc.items(), key=lambda kv: -kv[1]["clean_top1"])[:10]
out["top_clean_concentration"] = [{"fcode": k, **v} for k, v in top_clean]
out["clean_sum_over_150"] = sum(1 for v in clean_conc.values() if v["clean_sum"] > 150)
print(json.dumps(out, ensure_ascii=False, indent=1))
