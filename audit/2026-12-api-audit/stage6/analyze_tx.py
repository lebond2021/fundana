#!/usr/bin/env python3
"""对 tx_shadow 已采集的观测做二次统计（不再发请求）：TX 的净值日分布与同日可补数量。"""
from __future__ import annotations
import json, sqlite3
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
POOL = json.loads((HERE / "tx_pool.json").read_text(encoding="utf-8"))
AS_OF = POOL["as_of"]
CANON = POOL["canonical"]
conn = sqlite3.connect(str(HERE / "shadow62.db"))
conn.row_factory = sqlite3.Row
obs = {}
for r in conn.execute("SELECT code, nav_date, unit_nav, source_id FROM nav_obs WHERE vendor='tencent'"
                      " ORDER BY observed_at"):
    obs[(r["code"], r["source_id"])] = (r["nav_date"], r["unit_nav"])
latest = {}
for (code, sid), v in obs.items():
    if sid != "tx_year_all":
        latest[code] = v

out = {"as_of": AS_OF, "pools": {}}
for key, arr in POOL["pools"].items():
    dist = Counter()
    same_day_fill = []
    stale_has_value = []
    for c in arr:
        v = latest.get(c)
        if not v:
            dist["no_tx_row"] += 1
            continue
        d, unit = v
        dist["date_" + ("as_of" if d == AS_OF else ("newer" if d > AS_OF else "older"))] += 1
        c_has = c in CANON
        if d == AS_OF and not c_has:
            same_day_fill.append({"code": c, "unit": unit})
        elif d != AS_OF and c_has:
            stale_has_value.append({"code": c, "tx_date": d, "tx_unit": unit,
                                    "canon_unit": CANON[c]["unit"]})
    out["pools"][key] = {"n": len(arr), "tx_date_dist": dict(dist),
                         "same_day_fillable": len(same_day_fill),
                         "stale_but_canonical_has": len(stale_has_value),
                         "same_day_samples": same_day_fill[:8],
                         "stale_samples": stale_has_value[:6]}
tot_fill = sum(v["same_day_fillable"] for v in out["pools"].values())
out["total_same_day_fillable"] = tot_fill
print(json.dumps(out, ensure_ascii=False, indent=1))
(HERE / "tx_shadow_analysis.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
