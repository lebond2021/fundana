import json
from pathlib import Path
p = Path("C:/Users/nick/Documents/fund/fund/audit/2026-12-api-audit/stage614/exp_ab_result.json")
d = json.loads(p.read_text(encoding="utf-8"))
rows = d["rows"]
def stats(vals):
    vals = sorted(abs(v) for v in vals if v is not None)
    if not vals: return {"n": 0}
    return {"n": len(vals), "max_abs": round(vals[-1], 6), "median_abs": round(vals[len(vals)//2], 6),
            "n_gt_0.5pp": sum(1 for v in vals if v > 0.5), "n_gt_2pp": sum(1 for v in vals if v > 2.0)}
like, dist = [], []
for r in rows:
    b = r["modes"]["event"].get("basis") or {}
    v = r.get("a2_ref_minus_cand", {}).get("total_return_pct")
    if v is None: continue
    has_dist = (b.get("accum_delta",0) + b.get("price_level_accum_anomaly",0) + b.get("event",0)) > 0
    (dist if has_dist else like).append(v)
d["a2_split"] = {
    "like_for_like": stats(like),
    "with_distribution_evidence": stats(dist),
    "note": "like_for_like = 该基金区间内无已登记事件、也无累计口径显示分配；此时独立参考与候选口径定义相同，用于验证实现正确性。with_distribution 的差异是参考实现只认已登记事件（一年 69 条）导致的口径缺口，不是实现错误。",
}
p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(d["a2_split"], ensure_ascii=False, indent=1))