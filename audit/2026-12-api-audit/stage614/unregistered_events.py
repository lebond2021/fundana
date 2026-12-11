"""§4 决定性取证：日增长率与净值比不一致的日子 = 未登记的公司行为（分红/拆分）。

对 2025-12-10..2026-12-10 全库做窗口比较：
  ratio_pct = nav_t/nav_{t-1} - 1
  gap = growth_pct - ratio_pct
gap 显著（>0.3pp）且当日无事件 → 供应商增长率认为发生了分配，但事件表没有记录。
ratio < -20% 且无事件 → 疑似未登记拆分/折算。
"""
import json, sys
from pathlib import Path
sys.path.insert(0, "/opt/src")
import fundana.config as fcfg
fcfg.ROOT = Path("/app")
import sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
START, END = "2025-12-10", "2026-12-10"
ev = {(r[0], str(r[1])) for r in conn.execute(
    "SELECT fcode, ex_date FROM fund_corporate_action WHERE ex_date>=? AND ex_date<=?", (START, END))}
sql = """
WITH s AS (
  SELECT fcode, nav_date, unit_nav, acc_nav, growth_pct,
         LAG(unit_nav) OVER (PARTITION BY fcode ORDER BY nav_date) AS pn,
         LAG(acc_nav)  OVER (PARTITION BY fcode ORDER BY nav_date) AS pa
  FROM fund_nav_daily WHERE nav_date>=? AND nav_date<=?
)
SELECT fcode, nav_date, growth_pct, unit_nav, acc_nav, pn, pa FROM s
WHERE pn IS NOT NULL AND pn > 0 AND unit_nav IS NOT NULL
"""
gap_days, split_days, total_days, funds = [], [], 0, set()
for r in conn.execute(sql, (START, END)):
    total_days += 1
    funds.add(r["fcode"])
    ratio = (r["unit_nav"] / r["pn"] - 1.0) * 100.0
    key = (r["fcode"], str(r["nav_date"]))
    if key in ev:
        continue
    if r["growth_pct"] is not None:
        gap = float(r["growth_pct"]) - ratio
        if abs(gap) > 0.3:
            gap_days.append({"fcode": r["fcode"], "day": str(r["nav_date"]),
                             "growth_pct": round(float(r["growth_pct"]), 4),
                             "ratio_pct": round(ratio, 4), "gap_pp": round(gap, 4),
                             "acc_gap": None if (r["acc_nav"] is None or r["pa"] is None)
                             else round(float(r["acc_nav"]) - float(r["pa"]), 6)})
    if ratio < -20.0:
        split_days.append({"fcode": r["fcode"], "day": str(r["nav_date"]),
                           "ratio_pct": round(ratio, 4),
                           "growth_pct": None if r["growth_pct"] is None else round(float(r["growth_pct"]), 4)})
gap_funds = sorted({d["fcode"] for d in gap_days})
split_funds = sorted({d["fcode"] for d in split_days})
res = {"window": [START, END], "nav_days_compared": total_days, "funds": len(funds),
       "registered_events_in_window": len(ev),
       "growth_ratio_gap_days": len(gap_days), "growth_ratio_gap_funds": len(gap_funds),
       "gap_top": sorted(gap_days, key=lambda x: -abs(x["gap_pp"]))[:25],
       "unregistered_split_days": len(split_days), "unregistered_split_funds": len(split_funds),
       "split_top": split_days[:25],
       "gap_fund_sample": gap_funds[:50]}
Path("/out/unregistered_events.json").write_text(json.dumps(res, ensure_ascii=False, indent=1),
                                                 encoding="utf-8")
print(json.dumps({k: res[k] for k in ("nav_days_compared", "funds", "registered_events_in_window",
                                      "growth_ratio_gap_days", "growth_ratio_gap_funds",
                                      "unregistered_split_days", "unregistered_split_funds")},
                 ensure_ascii=False, indent=1))
print("gap_top:", json.dumps(res["gap_top"][:8], ensure_ascii=False))
print("split_top:", json.dumps(res["split_top"][:8], ensure_ascii=False))
