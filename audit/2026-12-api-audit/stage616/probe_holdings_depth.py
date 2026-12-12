"""Stage 6.16 §6 追加：持仓披露深度分布与深度突变（只读备份库）。

季报只披露前 N 名债券，所以 pct_nav 合计低是常态，不等于数据缺失；
真正要抓的是同一基金两期之间行数/合计突然塌陷（供应商格式变更），
那会让集中度指标和风险门在无声中翻转。
"""
import json
import sqlite3
import sys
from collections import Counter

DB = sys.argv[1] if len(sys.argv) > 1 else "backups/20261212T225926-daily/fundana.db"
conn = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
conn.row_factory = sqlite3.Row

picks = [r["fcode"] for r in conn.execute("SELECT DISTINCT fcode FROM screen_pick")]
rows = []
for code in picks:
    per = conn.execute(
        "SELECT report_period, COUNT(*) n, SUM(COALESCE(pct_nav,0)) alloc"
        " FROM fund_holding_bond WHERE fcode=? GROUP BY report_period"
        " ORDER BY report_period DESC LIMIT 2", (code,)).fetchall()
    if not per:
        rows.append({"fcode": code, "n": 0, "alloc": None, "prev_n": None})
        continue
    cur = per[0]
    prev = per[1] if len(per) > 1 else None
    rows.append({"fcode": code, "period": cur["report_period"], "n": cur["n"],
                 "alloc": round(cur["alloc"], 2),
                 "prev_period": prev["report_period"] if prev else None,
                 "prev_n": prev["n"] if prev else None,
                 "prev_alloc": round(prev["alloc"], 2) if prev else None})

n_dist = Counter(r["n"] for r in rows)
print("rows-count distribution:", dict(sorted(n_dist.items())))
print("n<=5:", sum(1 for r in rows if r["n"] <= 5), "of", len(rows))
over = [r for r in rows if r["alloc"] and r["alloc"] > 100]
print("alloc>100 (impossible):", len(over), over[:5])
drop = [r for r in rows if r["prev_n"] and r["prev_n"] >= 8 and r["n"] <= r["prev_n"] * 0.5]
print("depth collapse (prev>=8 -> now<=half):", len(drop))
print("collapse sample:", drop[:12])
json.dump({"rows": rows, "n_dist": {str(k): v for k, v in n_dist.items()},
           "depth_collapse": drop,
           "alloc_over_100": over},
          open("audit/2026-12-api-audit/stage616/holdings_depth.json", "w"),
          ensure_ascii=False, indent=1)
