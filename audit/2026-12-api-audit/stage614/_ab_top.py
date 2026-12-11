import json
from pathlib import Path
d = json.loads(Path("/s/exp_ab_result.json").read_text(encoding="utf-8"))
a1 = d["a1_ref_vs_prod"]
print("a1 metrics:", sorted(a1.keys()))
for m, v in a1.items():
    print("  a1", m, {kk: v.get(kk) for kk in ("n", "max_abs", "median_abs", "n_gt_tol")})
rows = d["rows"]
def diff(r):
    return r.get("a2_ref_minus_cand", {}).get("total_return_pct")
cand = [r for r in rows if diff(r) is not None]
cand.sort(key=lambda r: -abs(diff(r)))
for r in cand[:8]:
    ev = r["modes"]["event"]
    print(r["fcode"], "diff=", round(diff(r), 4), "cand=", ev.get("total_return_pct"),
          "ref=", r["ref"].get("total_return_pct"), "prod=", (r.get("prod") or {}).get("total_return_pct"),
          "basis=", ev.get("basis"), "span=", ev.get("span_days"), "days=", ev.get("days"))
