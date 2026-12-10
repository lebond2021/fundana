"""Stage 6.9 §6.2：截断（CAPS）对分位与正式分的影响（只读）。

方法：分位与生产同法（同风格组 n>=15，否则全局；并列取平均名次，
pct=100*(avg_rank-0.5)/n）。截断值来自 fund_metric（生产实际使用），
未截断值来自 raw_sharpe/raw_sortino/raw_calmar。
权重按 thresholds 组合推导：
  formal = 0.45*SHORT_FORMAL + 0.55*LONG_FORMAL
  w(sortino) = 0.45*0.12 + 0.55*0.06 = 0.087
  w(sharpe)  = 0.45*0.14 + 0.55*0.08 = 0.107
  w(calmar)  = 0.45*0.00 + 0.55*0.08 = 0.044   (另 long_core 0.05*0.60 只在 composite)
"""
import json, sqlite3, statistics, collections

FC = "fundana-risk-2026.12.1"
RUN = "20261210T171730-screen-b1afd9"
W = {"sortino": 0.087, "sharpe": 0.107, "calmar": 0.044}
CAP = {"sharpe": 5.0, "sortino": 10.0, "calmar": 20.0}
COL = {"sharpe": "sharpe", "sortino": "sortino", "calmar": "calmar_dec"}

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()

rows = [dict(r) for r in c.execute("""
  SELECT m.fcode, m.annual_dec, m.vol_dec, m.mdd_dec, m.sharpe, m.raw_sharpe,
         m.sortino, m.raw_sortino, m.calmar_dec, m.raw_calmar,
         m.sharpe_cap_hit, m.sortino_cap_hit, m.calmar_cap_hit,
         m.basis_quality, m.n_obs, s.style_code
    FROM fund_metric m LEFT JOIN fund_style s ON s.fcode=m.fcode
   WHERE m.period_days=365 AND m.formula_contract=?""", (FC,))]
out = {"n_rows": len(rows)}

def pct_ranks(vals):
    items = [(k, v) for k, v in vals.items() if v is not None]
    items.sort(key=lambda kv: kv[1])
    n = len(items)
    outm = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and items[j + 1][1] == items[i][1]:
            j += 1
        pct = 100.0 * (((i + 1 + j + 1) / 2.0) - 0.5) / n
        for k in range(i, j + 1):
            outm[items[k][0]] = pct
        i = j + 1
    return outm

scored = [r for r in rows if r["annual_dec"] is not None and r["basis_quality"] == "primary"]
out["scored_n"] = len(scored)
styles = collections.Counter(r["style_code"] or "unknown" for r in scored)
out["style_n"] = dict(styles)

def pool_pcts(key, capped):
    res = {}
    groups = collections.defaultdict(list)
    for r in scored:
        groups[r["style_code"] or "unknown"].append(r)
    col = COL[key]
    glob_vals = {r["fcode"]: (r[col] if capped else r["raw_" + key]) for r in scored}
    glob = pct_ranks(glob_vals)
    for st, members in groups.items():
        if len(members) >= 15:
            res.update(pct_ranks({r["fcode"]: (r[col] if capped else r["raw_" + key])
                                  for r in members}))
        else:
            for r in members:
                res[r["fcode"]] = glob.get(r["fcode"])
    return res

pcts = {}
for key in ("sortino", "sharpe", "calmar"):
    pcts[key] = {"capped": pool_pcts(key, True), "raw": pool_pcts(key, False)}

# ── 单指标影响 ─────────────────────────────────────────────
per_metric = {}
for key in ("sortino", "sharpe", "calmar"):
    cap_hit = sum(1 for r in scored if r[key + "_cap_hit"])
    col = COL[key]
    vals_c = [r[col] for r in scored if r[col] is not None]
    vals_r = [r["raw_" + key] for r in scored if r["raw_" + key] is not None]
    deltas = []
    for r in scored:
        pc, pr = pcts[key]["capped"].get(r["fcode"]), pcts[key]["raw"].get(r["fcode"])
        if pc is not None and pr is not None:
            deltas.append(pr - pc)
    deltas.sort()
    def q(v, p):
        if not v: return None
        k = (len(v) - 1) * p; f = int(k); hi = min(f + 1, len(v) - 1)
        return round(v[f] + (v[hi] - v[f]) * (k - f), 4)
    ties_c = collections.Counter(round(r[col], 6) for r in scored if r[col] is not None)
    ties_r = collections.Counter(round(r["raw_" + key], 6) for r in scored if r["raw_" + key] is not None)
    per_metric[key] = {
        "cap_hit_n": cap_hit, "cap_hit_rate": round(cap_hit / max(1, len(scored)), 4),
        "capped_min": min(vals_c) if vals_c else None, "capped_max": max(vals_c) if vals_c else None,
        "raw_min": round(min(vals_r), 4) if vals_r else None,
        "raw_max": round(max(vals_r), 4) if vals_r else None,
        "raw_q50": q(sorted(vals_r), 0.5), "raw_q95": q(sorted(vals_r), 0.95),
        "raw_q99": q(sorted(vals_r), 0.99),
        "delta_pct_mean": round(statistics.fmean(deltas), 4) if deltas else None,
        "delta_pct_q05": q(deltas, 0.05), "delta_pct_q50": q(deltas, 0.5),
        "delta_pct_q95": q(deltas, 0.95),
        "delta_pct_min": round(deltas[0], 4) if deltas else None,
        "delta_pct_max": round(deltas[-1], 4) if deltas else None,
        "n_delta_nonzero": sum(1 for d in deltas if abs(d) > 1e-9),
        "biggest_tie_capped": ties_c.most_common(3),
        "biggest_tie_raw": ties_r.most_common(3),
    }
out["per_metric"] = per_metric

# ── 组合影响（加权到 formal_score）──────────────────────────
delta_total = {}
for r in scored:
    d = 0.0
    ok = True
    for key, w in W.items():
        pc, pr = pcts[key]["capped"].get(r["fcode"]), pcts[key]["raw"].get(r["fcode"])
        if pc is None or pr is None:
            ok = False
            break
        d += w * (pr - pc)
    if ok:
        delta_total[r["fcode"]] = round(d, 4)
dv = sorted(delta_total.values())
def q2(p):
    if not dv: return None
    k = (len(dv) - 1) * p; f = int(k); hi = min(f + 1, len(dv) - 1)
    return round(dv[f] + (dv[hi] - dv[f]) * (k - f), 4)
out["delta_formal"] = {
    "n": len(dv), "mean": round(statistics.fmean(dv), 4),
    "q05": q2(0.05), "q50": q2(0.5), "q95": q2(0.95),
    "min": round(dv[0], 4), "max": round(dv[-1], 4),
    "n_gt_0_5": sum(1 for d in dv if abs(d) > 0.5),
    "n_gt_1_0": sum(1 for d in dv if abs(d) > 1.0),
    "n_gt_2_0": sum(1 for d in dv if abs(d) > 2.0),
}

# ── 生产 formal_score 上的排名影响 ─────────────────────────
dec = {}
for r in c.execute("SELECT fcode, scores_json, passed, layer_reached FROM screen_decision WHERE run_id=?", (RUN,)):
    try:
        sc = json.loads(r["scores_json"] or "{}")
    except Exception:
        continue
    dec[r["fcode"]] = {"formal": sc.get("formal_score"), "composite": sc.get("composite"),
                       "rank_score": sc.get("rank_score"), "passed": r["passed"],
                       "layer": r["layer_reached"]}
paired = [(f, v["formal"], delta_total[f]) for f, v in dec.items()
          if v["formal"] is not None and f in delta_total]
out["rank_impact"] = {"n_paired": len(paired)}
if paired:
    base = sorted(paired, key=lambda t: -t[1])
    adj = sorted(paired, key=lambda t: -(t[1] + t[2]))
    def top(s, k):
        return [t[0] for t in s[:k]]
    for k in (10, 50, 100, 300):
        a, b = set(top(base, k)), set(top(adj, k))
        out["rank_impact"]["top%d_overlap" % k] = round(len(a & b) / k, 4)
    # Spearman
    rb = {t[0]: i for i, t in enumerate(base)}
    ra = {t[0]: i for i, t in enumerate(adj)}
    n = len(base)
    d2 = sum((rb[f] - ra[f]) ** 2 for f in rb)
    out["rank_impact"]["spearman"] = round(1 - 6 * d2 / (n * (n * n - 1)), 6)
    out["rank_impact"]["mean_abs_rank_shift"] = round(
        statistics.fmean(abs(rb[f] - ra[f]) for f in rb), 3)
    out["rank_impact"]["max_rank_shift"] = max(abs(rb[f] - ra[f]) for f in rb)
    # 榜单代理：formal >= 62 的成员变化（不是真实榜单，仅阈值代理）
    for floor in (55.0, 62.0):
        a = {f for f, v, _ in paired if v >= floor}
        b = {f for f, v, d in paired if v + d >= floor}
        out["rank_impact"]["floor_%g" % floor] = {
            "base": len(a), "adjusted": len(b),
            "enter": len(b - a), "exit": len(a - b)}

# ── 替代方案比较：no-cap / winsor95 / bounded ───────────────
def bounded(v):
    return None if v is None else v / (1.0 + abs(v))
alts = {}
for name, fn in (("cap", lambda r, k: r[COL[k]]),
                 ("nocap", lambda r, k: r["raw_" + k]),
                 ("winsor95", None),
                 ("bounded", lambda r, k: bounded(r["raw_" + k]))):
    if name == "winsor95":
        maps = {}
        for key in ("sortino", "sharpe", "calmar"):
            vals = sorted(r["raw_" + key] for r in scored if r["raw_" + key] is not None)
            hi = vals[int(0.95 * (len(vals) - 1))]
            lo = vals[int(0.05 * (len(vals) - 1))]
            def _w(r, k, lo=lo, hi=hi):
                v = r["raw_" + k]
                return None if v is None else min(max(v, lo), hi)
            maps[key] = _w
        fn = lambda r, k: maps[k](r, k)
    sc = {}
    for key in ("sortino", "sharpe", "calmar"):
        groups = collections.defaultdict(list)
        for r in scored:
            groups[r["style_code"] or "unknown"].append(r)
        glob = pct_ranks({r["fcode"]: fn(r, key) for r in scored})
        for st, members in groups.items():
            if len(members) >= 15:
                sc.update(pct_ranks({r["fcode"]: fn(r, key) for r in members}))
            else:
                for r in members:
                    sc[r["fcode"]] = glob.get(r["fcode"])
        alts.setdefault(name, {})[key] = sc
    tot = {}
    for r in scored:
        s = 0.0
        ok = True
        for key, w in W.items():
            p = alts[name][key].get(r["fcode"])
            if p is None:
                ok = False; break
            s += w * p
        if ok:
            tot[r["fcode"]] = s
    alts[name] = tot
base_tot = alts["cap"]
out["alt_corr"] = {}
for name in ("nocap", "winsor95", "bounded"):
    common = [f for f in base_tot if f in alts[name]]
    common.sort(key=lambda f: -base_tot[f])
    rk_b = {f: i for i, f in enumerate(common)}
    rk_a = {f: i for i, f in enumerate(sorted(common, key=lambda f: -alts[name][f]))}
    n = len(common)
    d2 = sum((rk_b[f] - rk_a[f]) ** 2 for f in common)
    out["alt_corr"][name] = {
        "n": n,
        "spearman": round(1 - 6 * d2 / (n * (n * n - 1)), 6),
        "top100_overlap": round(len(set(common[:100]) & set(sorted(common, key=lambda f: -alts[name][f])[:100])) / 100, 4),
        "score_mean_abs_delta": round(statistics.fmean(abs(alts[name][f] - base_tot[f]) for f in common), 4),
        "score_max_delta": round(max(abs(alts[name][f] - base_tot[f]) for f in common), 4),
        "distinct_scores": len({round(v, 3) for v in alts[name].values()}),
    }
out["alt_corr"]["cap"] = {"n": len(base_tot), "distinct_scores": len({round(v, 3) for v in base_tot.values()})}

# ── 零回撤 / 零波动诊断 ────────────────────────────────────
out["zero_dd"] = {
    "mdd_zero": sum(1 for r in scored if (r["mdd_dec"] or 0) == 0),
    "mdd_zero_calmar_null": sum(1 for r in scored if (r["mdd_dec"] or 0) == 0 and r["calmar_dec"] is None),
    "vol_lt_0_1pct": sum(1 for r in scored if (r["vol_dec"] or 1) < 0.001),
    "raw_sortino_gt_100": sum(1 for r in scored if (r["raw_sortino"] or 0) > 100),
    "raw_calmar_gt_100": sum(1 for r in scored if (r["raw_calmar"] or 0) > 100),
    "sortino_cap_by_style": dict(collections.Counter(
        r["style_code"] or "unknown" for r in scored if r["sortino_cap_hit"])),
}
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
