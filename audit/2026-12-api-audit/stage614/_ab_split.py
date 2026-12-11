import json
from pathlib import Path
d = json.loads(Path("C:/Users/nick/Documents/fund/fund/audit/2026-12-api-audit/stage614/exp_ab_result.json").read_text(encoding="utf-8"))
rows = d["rows"]
def stats(vals):
    vals = [abs(v) for v in vals if v is not None]
    if not vals: return {"n": 0}
    vals.sort()
    return {"n": len(vals), "max": round(vals[-1],4), "median": round(vals[len(vals)//2],4),
            "gt0.5": sum(1 for v in vals if v > 0.5), "gt2": sum(1 for v in vals if v > 2.0)}
like, dist = [], []
for r in rows:
    ev = r["modes"]["event"]
    b = ev.get("basis") or {}
    d_pp = r.get("a2_ref_minus_cand", {}).get("total_return_pct")
    if d_pp is None: continue
    has_dist = (b.get("accum_delta",0) + b.get("price_level_accum_anomaly",0) + b.get("event",0)) > 0
    (dist if has_dist else like).append(d_pp)
print("like_for_like", stats(like))
print("with_distribution", stats(dist))
print("total", stats(like + dist))
