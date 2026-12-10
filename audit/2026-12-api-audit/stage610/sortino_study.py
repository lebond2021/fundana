
"""Stage 6.10 P0-4 §7.2：短债 Sortino 退化的候选方案研究（A/B/C/D）。

只读生产库；用 gen97 真实榜单成员与其指标。所有百分位都在风格组内计算（与引擎一致）。
"""
import json, sqlite3, sys
from statistics import median
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, "/app")
from fundana.screen.scoring import percentile_ranks  # noqa: E402
from fundana.screen import thresholds as T  # noqa: E402

c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
RUN = c.execute("SELECT run_id FROM screen_run ORDER BY rowid DESC LIMIT 1").fetchone()[0]
CONTRACT = "fundana-risk-2026.12.1"
DIMS = {"return_1m": (30, "total_return_pct", True), "return_3m": (90, "total_return_pct", True),
        "return_6m": (180, "total_return_pct", True), "return_1y": (365, "total_return_pct", True),
        "return_3y": (1095, "total_return_pct", True)}
SCALARS = {"sharpe": (365, "sharpe", True), "sortino": (365, "sortino", True),
           "calmar": (365, "calmar_dec", True), "mdd": (365, "mdd_dec", False),
           "vol": (365, "vol_dec", False), "non_negative": (365, "non_negative_ratio_pct", True),
           "annual_1y": (365, "annual_dec", True), "annual_3y": (1095, "annual_dec", True),
           "consistency": (1095, "non_negative_ratio_pct", True),
           "mdd_3y": (1095, "mdd_dec", False), "vol_3y": (1095, "vol_dec", False),
           "calmar_3y": (1095, "calmar_dec", True), "sortino_3y": (1095, "sortino", True),
           "mdd_5y": (1825, "mdd_dec", False)}

dec = {}
for r in c.execute("SELECT fcode, period_days, * FROM fund_metric WHERE formula_contract=?", (CONTRACT,)):
    dec.setdefault(r["fcode"], {})[r["period_days"]] = dict(r)

members = []
for r in c.execute("SELECT fcode, style_code, scores_json FROM screen_decision WHERE run_id=?"
                   " AND scores_json IS NOT NULL", (RUN,)):
    try:
        s = json.loads(r["scores_json"])
    except Exception:
        continue
    if not s.get("composite"):
        continue
    members.append({"fcode": r["fcode"], "style": r["style_code"], "s": s})

out = {"run_id": RUN, "contract": CONTRACT, "total_members": len(members),
       "by_style": {}, "bond_short": {}, "cap": {}, "sensitivity": {}}

# ---------- 全市场/分风格 cap 与并列结构 ----------
def cap_stats(rows):
    so = [(r["fcode"], (dec.get(r["fcode"], {}).get(365) or {})) for r in rows]
    vals = [(f, m.get("sortino"), m.get("raw_sortino"), m.get("sortino_cap_hit")) for f, m in so]
    have = [v for v in vals if v[1] is not None]
    distinct = len({round(v[1], 6) for v in have})
    return {"n": len(rows), "sortino_null": len(vals) - len(have), "distinct": distinct,
            "distinct_ratio": round(distinct / len(have), 4) if have else None,
            "cap_hit": sum(1 for v in have if v[3]),
            "cap_hit_ratio": round(sum(1 for v in have if v[3]) / len(have), 4) if have else None,
            "at_cap_share": (round(sum(1 for v in have if abs(v[1] - 10.0) < 1e-9) / len(have), 4)
                             if have else None)}

styles = {}
for m in members:
    styles.setdefault(m["style"], []).append(m)
for st, rows in sorted(styles.items(), key=lambda kv: -len(kv[1])):
    if len(rows) < 30:
        continue
    out["by_style"][st] = cap_stats(rows)

# ---------- bond_short：A/B/C/D ----------
bs = styles.get("bond_short", [])
if len(bs) < 30:
    print(json.dumps({"error": "bond_short too small", "n": len(bs)}, ensure_ascii=False)); sys.exit(0)

pct = {}
for key, (period, field, hib) in {**DIMS, **SCALARS}.items():
    vals = {}
    for m in bs:
        row = dec.get(m["fcode"], {}).get(period)
        if row is None:
            continue
        v = row.get(field)
        if key == "sortino" and v is not None:
            pass
        vals[m["fcode"]] = v
    for k, v in percentile_ranks(vals, higher_is_better=hib).items():
        pct.setdefault(k, {})[key] = v

w_sc = T.SHORT_CORE_WEIGHTS
w_sc_b = {k: v for k, v in w_sc.items() if k != "sortino"}
den_b = sum(w_sc_b.values())
w_sf = T.SHORT_FORMAL_WEIGHTS
w_sf_b = {k: v for k, v in w_sf.items() if k != "sortino"}
den_sf_b = sum(w_sf_b.values())

def weighted(p, w, renorm=False):
    if not renorm:
        return round(sum(wt * (p.get(k) or 0.0) for k, wt in w.items()), 4)
    avail = [(k, wt) for k, wt in w.items() if p.get(k) is not None]
    den = sum(wt for _, wt in avail)
    return round(sum(wt * (p[k] or 0.0) for k, wt in avail) / den, 4) if den else 0.0

def composite(short_core, long_core):
    return round(T.CORE_COMBO["short"] * short_core + T.CORE_COMBO["long"] * long_core, 4)

# C：下行偏差替代 sortino（downside_dev 由 raw_sortino 与年化反推）
c_vals = {}
for m in bs:
    row = dec.get(m["fcode"], {}).get(365) or {}
    raw = row.get("raw_sortino"); ann = row.get("annual_dec")
    if raw in (None, 0) or ann is None:
        c_vals[m["fcode"]] = None
    else:
        dd = (ann / 100.0) / raw
        c_vals[m["fcode"]] = dd if dd > 0 else None
pct_c = percentile_ranks(c_vals, higher_is_better=False) if any(v for v in c_vals.values()) else {}

# D：把 cap 从 10 放到 20（风险分辨率敏感性）
pct_d = {}
raw_vals = {}
for m in bs:
    row = dec.get(m["fcode"], {}).get(365) or {}
    rv = row.get("raw_sortino")
    raw_vals[m["fcode"]] = None if rv is None else max(min(rv, 20.0), -20.0)
pct_d = percentile_ranks(raw_vals, higher_is_better=True)

rows = []
for m in bs:
    p = pct.get(m["fcode"], {})
    pc = dict(p); pc["sortino"] = pct_c.get(m["fcode"])
    pd = dict(p); pd["sortino"] = pct_d.get(m["fcode"])
    a = m["s"]
    long_core = a.get("long_core") or 0.0
    sc_a = a.get("short_core") or 0.0
    sc_b = weighted(p, w_sc_b, renorm=False) / den_b * sum(w_sc.values()) if den_b else 0.0
    # 保持 0..100 量纲：缺 sortino 时 A 会丢 0.15*0 → B 用剩余权重归一化后再缩放回原权重和
    sc_b = round(sc_b / sum(w_sc.values()), 4)
    sc_c = weighted(pc, w_sc, renorm=False)
    sc_d = weighted(pd, w_sc, renorm=False)
    sc_a2 = weighted(p, w_sc, renorm=False)
    rows.append({"fcode": m["fcode"], "A": composite(sc_a2, long_core), "A_prod": a.get("composite"),
                 "sc_a": sc_a, "sc_a2": sc_a2, "long_core": long_core,
                 "B": composite(sc_b, long_core), "C": composite(sc_c, long_core),
                 "D": composite(sc_d, long_core), "sc_b": sc_b, "sc_c": sc_c, "sc_d": sc_d,
                 "sortino": (dec.get(m["fcode"], {}).get(365) or {}).get("sortino"),
                 "raw_sortino": (dec.get(m["fcode"], {}).get(365) or {}).get("raw_sortino"),
                 "cap_hit": (dec.get(m["fcode"], {}).get(365) or {}).get("sortino_cap_hit"),
                 "flat_ratio": (dec.get(m["fcode"], {}).get(365) or {}).get("flat_ratio_pct"),
                 "annual": (dec.get(m["fcode"], {}).get(365) or {}).get("annual_dec")})

def ranks(vals):
    order = sorted(range(len(vals)), key=lambda i: (-vals[i], i))
    r = [0] * len(vals)
    for pos, i in enumerate(order):
        r[i] = pos + 1
    return r

def spearman(x, y):
    rx, ry = ranks(x), ranks(y)
    n = len(x)
    mx = sum(rx) / n; my = sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx) ** 0.5
    vy = sum((b - my) ** 2 for b in ry) ** 0.5
    return round(cov / (vx * vy), 6) if vx and vy else None

def overlap(ra, rb, k):
    sa = {r["fcode"] for r in sorted(rows, key=lambda r: -r[ra])[:k]}
    sb = {r["fcode"] for r in sorted(rows, key=lambda r: -r[rb])[:k]}
    return len(sa & sb)

base = [r["A"] for r in rows]
res = {"n": len(rows), "distinct_scores": {}, "ties": {}, "spearman_vs_A": {},
       "top_overlap": {}, "rank_shift": {}, "gate": {}, "contribution": {}, "sensitivity": {}}
for k in ("A", "B", "C", "D"):
    vals = [r[k] for r in rows if r[k] is not None]
    res["distinct_scores"][k] = len({round(v, 4) for v in vals})
    res["spearman_vs_A"][k] = spearman(base, [r[k] for r in rows])
    res["top_overlap"][k] = {str(n): overlap("A", k, n) for n in (20, 50, 100)}
    rd = ranks([r[k] for r in rows]); ra = ranks(base)
    d = [abs(a - b) for a, b in zip(ra, rd)]
    res["rank_shift"][k] = {"max": max(d), "median": median(d),
                            "gt10": sum(1 for x in d if x > 10)}
    res["gate"][k] = {"composite_ge_62": sum(1 for r in rows if (r[k] or 0) >= 62.0),
                      "in_out_vs_A": sum(1 for r in rows if ((r[k] or 0) >= 62.0) != ((r["A"] or 0) >= 62.0))}

# 贡献分解（A 的 short_core 各项）
p = {m["fcode"]: pct.get(m["fcode"], {}) for m in bs}
contrib = {}
score_vals = [r["A"] for r in rows]
for key, wt in w_sc.items():
    raw = [p[r["fcode"]].get(key) for r in rows]
    have = [(x, r["A"]) for x, r in zip(raw, rows) if x is not None]
    m = sum(x for x, _ in have) / len(have) if have else 0.0
    sd = (sum((x - m) ** 2 for x, _ in have) / len(have)) ** 0.5 if have else 0.0
    contrib[key] = {"weight": wt, "mean_pct": round(m, 4), "sd_pct": round(sd, 4),
                    "sd_x_weight": round(sd * wt, 4),
                    "distinct": len({round(x, 6) for x, _ in have}),
                    "missing": sum(1 for x in raw if x is None),
                    "corr_with_A": spearman([x for x, _ in have], [y for _, y in have])}
tot = sum(v["sd_x_weight"] for v in contrib.values()) or 1.0
for k, v in contrib.items():
    v["share_of_dispersion"] = round(v["sd_x_weight"] / tot, 4)
res["contribution"] = contrib
# 组内 sortino 与收益/风险的秩相关
so = [(p[r["fcode"]].get("sortino"), p[r["fcode"]].get("vol"), p[r["fcode"]].get("sharpe"))
      for r in rows]
so = [x for x in so if None not in x]
if len(so) > 10:
    res["rank_corr"] = {"sortino_vs_vol": spearman([x[0] for x in so], [x[1] for x in so]),
                        "sortino_vs_sharpe": spearman([x[0] for x in so], [x[2] for x in so]),
                        "n": len(so)}

# 敏感性：flat_ratio 高（报价被四舍五入成平坦）与低的两组的 A→B 位移
for label, sel in (("flat_ge_30", [r for r in rows if (r["flat_ratio"] or 0) >= 30]),
                   ("flat_lt_5", [r for r in rows if (r["flat_ratio"] or 0) < 5])):
    if len(sel) < 10:
        continue
    ra = ranks([r["A"] for r in sel]); rb = ranks([r["B"] for r in sel])
    d = [abs(a - b) for a, b in zip(ra, rb)]
    res["sensitivity"][label] = {"n": len(sel), "max_shift": max(d), "median_shift": median(d),
                                 "spearman_A_B": spearman([r["A"] for r in sel], [r["B"] for r in sel])}

res["cap_in_group"] = cap_stats(bs)
res["fidelity"] = {"prod_vs_recomputed_mean_abs": round(
    sum(abs(r["A"] - (r["A_prod"] or 0)) for r in rows) / len(rows), 4),
    "prod_vs_recomputed_max_abs": round(max(abs(r["A"] - (r["A_prod"] or 0)) for r in rows), 4)}
res["sortino_null_n"] = sum(1 for r in rows if r["sortino"] is None)
res["examples"] = sorted([r for r in rows if r["cap_hit"]], key=lambda r: -(r["raw_sortino"] or 0))[:10]
out["bond_short"] = res
json.dump(out, sys.stdout, ensure_ascii=False)