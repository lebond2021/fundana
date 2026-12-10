
import io, json, os
HERE = os.path.dirname(os.path.abspath(__file__))
p = os.path.join(HERE, "dj_pagination_result.json")
d = json.load(io.open(p, encoding="utf-8"))
prod = {
 "028480": {"name": "华夏鼎庆三个月定开债券A?", "canonical_rows": 0},
 "028481": {"canonical_rows": 0},
 "029576": {"canonical_rows": 0},
 "029577": {"name": "申万菱信臻利债券C", "canonical_rows": 0},
 "213907": {"name": "宝盈增强收益债券A/B(后端)", "canonical_rows": 0,
            "em_pzd": "provider_null: 缺少 Data_netWorthTrend (2026-11-05)"},
}
for code, rec in d["codes"].items():
    nav = (rec.get("paged_value_on_as_of") or {}).get("nav")
    rec["canonical_rows"] = 0
    rec["placeholder_suspect"] = bool(rec["distinct_values"] == 1 and nav
                                      and float(nav) == 1.0 and rec["paged_rows"] <= 1)
    rec["incremental_value"] = ("real_history" if rec["paged_rows"] > 1
                                else ("single_row_at_par" if rec["paged_rows"] == 1
                                      else "none"))
    rec["note"] = ("东财该代码无净值（后端份额），蛋卷给 508 行真实历史 → 唯一实际增量"
                   if code == "213907" else
                   "单行 1.0000，疑似发行期/占位；未经成立日确认前不得当正式净值")
d["production_canonical"] = prod
d["conclusion"] = {
 "pagination_verified": all(r["equal_single_vs_paged"] for r in d["codes"].values()),
 "max_pages_seen": max(r["paged"]["pages"] for r in d["codes"].values()),
 "real_increment_funds": [c for c, r in d["codes"].items() if r["incremental_value"] == "real_history"],
 "single_row_at_par": [c for c, r in d["codes"].items() if r["incremental_value"] == "single_row_at_par"],
 "over_page_behavior": "page 越界返回 0 行且 total_items=0（不能用它判断有无更多数据）",
}
json.dump(d, io.open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(d["conclusion"], ensure_ascii=False, indent=1))
print(json.dumps({c: {"rows": r["paged_rows"], "val": (r["paged_value_on_as_of"] or {}).get("nav"),
                      "flag": r["incremental_value"]} for c, r in d["codes"].items()},
                 ensure_ascii=False, indent=1))
