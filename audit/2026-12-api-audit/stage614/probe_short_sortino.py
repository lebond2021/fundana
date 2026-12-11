
# -*- coding: utf-8 -*-
"""Stage 6.14 C: bond_short Sortino A/B/C/D (read-only). Cohort = scored members."""
import json, sqlite3, sys
from statistics import median
sys.path.insert(0, "/app")
from fundana.screen.scoring import percentile_ranks
from fundana.screen import thresholds as T

c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
RUN = c.execute("SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()[0]
CONTRACT = "fundana-risk-2026.12.1"
KEYS = {"return_1m": (30, "total_return_pct", True), "return_3m": (90, "total_return_pct", True),
        "sharpe": (365, "sharpe", True), "sortino": (365, "sortino", True),
        "vol": (365, "vol_dec", False)}
dec = {}
for r in c.execute("SELECT * FROM fund_metric WHERE formula_contract=?", (CONTRACT,)):
    dec.setdefault(r["fcode"], {})[r["period_days"]] = dict(r)

rows = [dict(r) for r in c.execute(
    "SELECT fcode, scores_json, passed, layer_reached FROM screen_decision"
    " WHERE run_id=? AND style_code='bond_short'", (RUN,))]
scored = []
for r in rows:
    try:
        s = json.loads(r["scores_json"] or "{}")
    except Exception:
        s = {}
    if s.get("composite") is None:
        continue
    r["s"] = s
    scored.append(r)
out = {"run_id": RUN, "contract": CONTRACT,
       "cohort": {"decisions_bond_short": len(rows), "scored_with_composite": len(scored)}}

have = [r for r in scored if (dec.get(r["fcode"], {}).get(365) or {}).get("sortino") is not None]
capn = [r for r in have if dec[r["fcode"]][365].get("sortino_cap_hit")]
out["cohort"].update({"scored_with_sortino": len(have), "cap_hit": len(capn),
                      "cap_hit_pct": round(100.0 * len(capn) / len(have), 2),
                      "cap_hit_pct_of_scored": round(100.0 * len(capn) / len(scored), 2),
                      "distinct_capped": len({round(dec[r["fcode"]][365]["sortino"], 6) for r in have}),
                      "distinct_raw": len({round(dec[r["fcode"]][365]["raw_sortino"], 6) for r in have
                                           if dec[r["fcode"]][365].get("raw_sortino") is not None})})

bs = have
pct = {}
for key, (period, field, hib) in KEYS.items():
    vals = {r["fcode"]: (dec.get(r["fcode"], {}).get(period) or {}).get(field) for r in bs}
    for k, v in percentile_ranks(vals, higher_is_better=hib).items():
        pct.setdefault(k, {})[key] = v

w = dict(T.SHORT_CORE_WEIGHTS)
w_b = {k: v for k, v in w.items() if k != "sortino"}
sumb = sum(w_b.values())
w_b = {k: v / sumb for k, v in w_b.items()}
dd = {}
for r in bs:
    m = dec[r["fcode"]][365]
    raw, ann = m.get("raw_sortino"), m.get("annual_dec")
    dd[r["fcode"]] = None if (raw in (None, 0) or ann is None) else ((ann) / raw if (ann / raw) > 0 else None)
pct_c = percentile_ranks(dd, higher_is_better=False)
raw20 = {}
for r in bs:
    rv = dec[r["fcode"]][365].get("raw_sortino")
    raw20[r["fcode"]] = None if rv is None else max(min(rv, 20.0), -20.0)
pct_d = percentile_ranks(raw20, higher_is_better=True)

def wprod(p, wts):
    return round(sum(wt * (p.get(k) or 0.0) for k, wt in wts.items()), 4)

def wrenorm(p, wts):
    return round(sum(wt * (p.get(k) or 0.0) for k, wt in wts.items()) / sum(wts.values()), 4)

def comp(sc, lc):
    return None if sc is None or lc is None else round(T.CORE_COMBO["short"] * sc + T.CORE_COMBO["long"] * lc, 4)

recs = []
for r in bs:
    f = r["fcode"]; p = pct.get(f, {}); lc = r["s"].get("long_core")
    pc = dict(p); pc["sortino"] = pct_c.get(f)
    pd = dict(p); pd["sortino"] = pct_d.get(f)
    recs.append({"fcode": f, "A": comp(wprod(p, w), lc), "B": comp(wrenorm(p, w_b), lc),
                 "C": comp(wprod(pc, w), lc), "D": comp(wprod(pd, w), lc),
                 "prod": r["s"].get("composite"), "prod_sc": r["s"].get("short_core"),
                 "sc_A": wprod(p, w), "sortino": dec[f][365]["sortino"],
                 "raw": dec[f][365].get("raw_sortino"), "dd": dd.get(f),
                 "cap": bool(dec[f][365].get("sortino_cap_hit")), "long_core": lc})

def ranks(vals):
    order = sorted(range(len(vals)), key=lambda i: (-(vals[i] if vals[i] is not None else -9e9), i))
    o = [0] * len(vals)
    for pos, i in enumerate(order): o[i] = pos + 1
    return o

def spearman(x, y):
    pairs = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    if len(pairs) < 3: return None
    rx, ry = ranks([a for a, _ in pairs]), ranks([b for _, b in pairs])
    n = len(rx); mx = sum(rx) / n; my = sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx) ** 0.5; vy = sum((b - my) ** 2 for b in ry) ** 0.5
    return round(cov / (vx * vy), 4) if vx and vy else None

def top(k, key):
    return [r["fcode"] for r in sorted(recs, key=lambda r: -(r[key] if r[key] is not None else -9e9))[:k]]

base = [r["A"] for r in recs]
res = {"n": len(recs), "distinct_composite": {}, "distinct_sortino_proxy": {}, "spearman_vs_A": {},
       "top_overlap_vs_A": {}, "rank_shift_vs_A": {}, "gate": {}, "score_range": {}}
prox = {"A": lambda r: r["sortino"], "B": lambda r: None, "C": lambda r: r["dd"], "D": lambda r: r["raw"]}
for k in ("A", "B", "C", "D"):
    vals = [r[k] for r in recs if r[k] is not None]
    res["distinct_composite"][k] = len({round(v, 4) for v in vals})
    pv = [prox[k](r) for r in recs if prox[k](r) is not None]
    res["distinct_sortino_proxy"][k] = len({round(v, 6) for v in pv}) if pv else None
    res["spearman_vs_A"][k] = spearman(base, [r[k] for r in recs])
    res["top_overlap_vs_A"][k] = {str(n): len(set(top(n, "A")) & set(top(n, k))) for n in (20, 50, 100)}
    ra, rk = ranks(base), ranks([r[k] for r in recs])
    d = [abs(a - b) for a, b in zip(ra, rk)]
    res["rank_shift_vs_A"][k] = {"max": max(d), "median": median(d), "gt10": sum(1 for x in d if x > 10)}
    g = {}
    for thr in (60.0, 62.0):
        ia = {r["fcode"] for r in recs if (r["A"] or 0) >= thr}
        ik = {r["fcode"] for r in recs if (r[k] or 0) >= thr}
        g[str(int(thr))] = {"in_A": len(ia), "in_k": len(ik), "entered": len(ik - ia), "left": len(ia - ik)}
    res["gate"][k] = g
    res["score_range"][k] = [min(vals), max(vals)] if vals else None
out["candidates"] = res
out["prod_vs_A"] = {"spearman": spearman([r["prod"] for r in recs], base),
                    "median_abs_diff": round(median([abs((r["prod"] or 0) - (r["A"] or 0)) for r in recs]), 4),
                    "max_abs_diff": round(max(abs((r["prod"] or 0) - (r["A"] or 0)) for r in recs), 4)}
out["top20"] = {k: top(20, k) for k in ("A", "B", "C", "D")}
# C ranking detail: does C reorder only by dd? check rank corr of dd pct vs sortino pct
out["pct_corr_sortino_vs_dd"] = spearman([r["sortino"] for r in recs], [r["dd"] for r in recs])
print(json.dumps(out, ensure_ascii=True, indent=1))
