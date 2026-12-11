import json
from pathlib import Path
p = Path("C:/Users/nick/Documents/fund/fund/audit/2026-12-api-audit/stage614/exp_ab_result.json")
d = json.loads(p.read_text(encoding="utf-8"))
print("keys", list(d.keys()))
for m, v in d["a1_ref_vs_prod"].items():
    print("a1", m, {k: v.get(k) for k in ("n","max_abs","median_abs","n_gt_tol")})
for m, v in d["a2_ref_vs_candidate"].items():
    print("a2", m, {k: v.get(k) for k in ("n","max_abs","median_abs","n_gt_0.5pp","n_gt_tol")})
print("event_usage", d["event_usage"])
rows = d["rows"]
top = sorted([r for r in rows if r.get("a2_ref_minus_cand",{}).get("total_return_pct") is not None],
             key=lambda r: -abs(r["a2_ref_minus_cand"]["total_return_pct"]))[:6]
for r in top:
    ev = r["modes"]["event"]
    print(r["fcode"], "diff", round(r["a2_ref_minus_cand"]["total_return_pct"],3),
          "cand", round(ev["total_return_pct"],3), "ref", round(r["ref"]["total_return_pct"],3),
          "prod", (r.get("prod") or {}).get("total_return_pct"), "basis", ev["basis"])
print("n_rows", len(rows))
