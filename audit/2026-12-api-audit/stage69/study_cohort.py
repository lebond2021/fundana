
"""Stage 6.9 §11：季度队列策略对照研究（PIT 快照面板 + nav 前向收益）。

口径与限制（写进报告）：
- 特征来自 fund_metric_snapshot 季末快照（PIT 只到"快照存在"，不代表当时可见）；
- 前向收益/回撤来自 fund_nav_daily.acc_nav（缺 acc_nav 的基金不参与），按最近观测取点；
- 组合级回撤/波动用**月度采样**（t+30/60/90/120/150/180 六个点），会低估真实日频回撤；
- 费用用 fund_profile.recurring_fee_pct 当前值（非 PIT，费率变动极少，标注为限制）；
- 风格用当前 fund_style.style_code（非 PIT，标注为限制）；
- v11 代理缺 consistency / sortino_3y 维度，按 renormalize 处理，不是生产 v11 的逐位复现。
"""
from __future__ import annotations
import json, math, random, sqlite3, sys
from bisect import bisect_left
from datetime import date, timedelta
from statistics import mean, pstdev

sys.stdout.reconfigure(encoding="utf-8")
DB = "file:/app/var/db/fundana.db?mode=ro"
conn = sqlite3.connect(DB, uri=True)
conn.row_factory = sqlite3.Row

COHORTS = ["2023-12-31","2024-03-31","2024-06-30","2024-09-30","2024-12-31",
           "2025-03-31","2025-06-30","2025-09-30","2025-12-31",
           "2026-03-31","2026-06-30","2026-09-30"]
OFFSETS = [-180,-90,-30,0,30,60,90,120,150,180]
TOL = 12

def d(s): return date.fromisoformat(s)

def style_map():
    m = {}
    for r in conn.execute("select fcode, style_code from fund_style"):
        m[r["fcode"]] = r["style_code"]
    return m

def fee_map():
    m = {}
    for r in conn.execute("select fcode, recurring_fee_pct from fund_profile"):
        if r["recurring_fee_pct"] is not None:
            m[r["fcode"]] = float(r["recurring_fee_pct"])
    return m

def snapshot(as_of):
    out = {}
    for r in conn.execute("select * from fund_metric_snapshot where as_of=?", (as_of,)):
        out.setdefault(r["fcode"], {})[int(r["period_days"])] = dict(r)
    return out

def nav_points(cohort):
    """返回 {fcode: {offset: (nav_date, acc_nav)}}，取最近观测（<=TOL 天）。"""
    c = d(cohort)
    targets = [(o, (c + timedelta(days=o)).toordinal()) for o in OFFSETS]
    lo = (c + timedelta(days=-200)).isoformat()
    hi = (c + timedelta(days=200)).isoformat()
    best = {}
    cur = None
    for r in conn.execute("select fcode, nav_date, acc_nav from fund_nav_daily "
                          "where nav_date between ? and ? order by fcode, nav_date", (lo, hi)):
        v = r["acc_nav"]
        if v is None or v <= 0:
            continue
        fc = r["fcode"]
        if fc != cur:
            cur = fc
            best[fc] = {}
        slot = best[fc]
        od = d(r["nav_date"]).toordinal()
        for off, t in targets:
            dist = abs(od - t)
            if dist > TOL:
                continue
            prev = slot.get(off)
            if prev is None or dist < prev[2]:
                slot[off] = (r["nav_date"], float(v), dist)
    return {fc: {o: (v[0], v[1]) for o, v in slot.items()} for fc, slot in best.items() if slot}

def pct_rank(vals, higher_better=True):
    """平均名次分位（0-100），None 保持 None。"""
    idx = [(i, v) for i, v in enumerate(vals) if v is not None]
    if len(idx) < 3:
        return [None] * len(vals)
    idx.sort(key=lambda x: x[1])
    ranks = {}
    i = 0
    while i < len(idx):
        j = i
        while j + 1 < len(idx) and idx[j + 1][1] == idx[i][1]:
            j += 1
        avg = (i + j) / 2.0 + 1
        for k in range(i, j + 1):
            ranks[idx[k][0]] = avg
        i = j + 1
    n = len(idx)
    out = [None] * len(vals)
    for i, v in enumerate(vals):
        if v is None:
            continue
        p = 100.0 * (ranks[i] - 0.5) / n
        out[i] = p if higher_better else 100.0 - p
    return out

def grouped_rank(codes, values, styles, higher_better=True, min_n=15):
    groups = {}
    for i, c in enumerate(codes):
        groups.setdefault(styles.get(c, "?"), []).append(i)
    out = [None] * len(codes)
    for g, idxs in groups.items():
        sub = [values[i] for i in idxs]
        if len(idxs) < min_n:
            continue
        r = pct_rank(sub, higher_better)
        for k, i in enumerate(idxs):
            out[i] = r[k]
    rest = [i for i in range(len(codes)) if out[i] is None]
    if rest:
        r = pct_rank([values[i] for i in rest], higher_better)
        for k, i in enumerate(rest):
            out[i] = r[k]
    return out

def weighted(pcts, weights, renormalize=False):
    s = 0.0; w = 0.0
    for k, wt in weights.items():
        v = pcts.get(k)
        if v is None:
            if not renormalize:
                continue
            continue
        s += wt * v; w += wt
    if w <= 0:
        return 0.0
    return s / w if renormalize else s

W_SHORT_CORE = {"return_1m":0.20,"return_3m":0.20,"sharpe":0.30,"sortino":0.15,"vol":0.15}
W_LONG_CORE  = {"annual_3y":0.22,"mdd_3y":0.18,"vol_3y":0.10,"calmar_3y":0.10,
                "mdd_5y":0.12,"sortino_3y":0.05,"calmar":0.05,"mdd":0.05}
W_SHORT_FORMAL = {"return_6m":0.16,"return_1y":0.14,"annual_1y":0.14,"sharpe":0.14,
                  "sortino":0.12,"mdd":0.10,"vol":0.10,"non_negative":0.10}
W_LONG_FORMAL = {"annual_1y":0.12,"annual_3y":0.10,"return_1y":0.08,"return_3y":0.05,
                 "sharpe":0.08,"sortino":0.06,"calmar":0.08,"mdd":0.04,"mdd_3y":0.12,
                 "vol_3y":0.08,"calmar_3y":0.10,"non_negative":0.04,"fee":0.03,"scale":0.02}

def spearman(xs, ys):
    n = len(xs)
    if n < 5:
        return None
    def rk(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0]*len(v); i = 0
        while i < len(order):
            j = i
            while j+1 < len(order) and v[order[j+1]] == v[order[i]]:
                j += 1
            avg = (i+j)/2.0 + 1
            for k in range(i, j+1):
                r[order[k]] = avg
            i = j+1
        return r
    rx, ry = rk(xs), rk(ys)
    mx, my = mean(rx), mean(ry)
    num = sum((a-mx)*(b-my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a-mx)**2 for a in rx) * sum((b-my)**2 for b in ry))
    return num/den if den > 0 else None

STYLES = style_map()
FEES = fee_map()
RESULT = {"cohorts": [], "notes": []}

for cohort in COHORTS:
    snap = snapshot(cohort)
    if not snap:
        continue
    pts = nav_points(cohort)
    codes = sorted(snap)
    rows = []
    for fc in codes:
        p = pts.get(fc, {})
        t = p.get(0)
        if not t:
            continue
        v0 = t[1]
        def ret(off):
            q = p.get(off)
            if not q:
                return None
            return q[1]/v0 - 1.0
        r1m, r3m, r6m = ret(-30), ret(-90), ret(-180)
        f30, f90, f180 = ret(30), ret(90), ret(180)
        s1 = snap[fc].get(365, {})
        s3 = snap[fc].get(1095, {})
        s5 = snap[fc].get(1825, {})
        rows.append({
            "fcode": fc, "style": STYLES.get(fc, "unknown"),
            "r1m": r1m, "r3m": r3m, "r6m": r6m,
            "f30": f30, "f90": f90, "f180": f180,
            "annual_1y": s1.get("annual_dec"), "vol_1y": s1.get("vol_dec"),
            "mdd_1y": s1.get("mdd_dec"), "sharpe": s1.get("sharpe"),
            "sortino": s1.get("sortino"), "calmar": s1.get("calmar_dec"),
            "non_negative": s1.get("non_negative_ratio_pct"),
            "cov_1y": s1.get("coverage_ratio"),
            "annual_3y": s3.get("annual_dec"), "vol_3y": s3.get("vol_dec"),
            "mdd_3y": s3.get("mdd_dec"), "calmar_3y": s3.get("calmar_dec"),
            "sortino_3y": s3.get("sortino"), "cov_3y": s3.get("coverage_ratio"),
            "mdd_5y": s5.get("mdd_dec"), "cov_5y": s5.get("coverage_ratio"),
            "fee": FEES.get(fc),
        })
    if len(rows) < 100:
        continue
    cds = [r["fcode"] for r in rows]
    def col(k): return [r[k] for r in rows]
    # 资格：1 年指标齐 + 覆盖率 >=0.9
    pool = []
    for r in rows:
        if r["annual_1y"] is None or r["sharpe"] is None or r["mdd_1y"] is None:
            continue
        if (r["cov_1y"] or 0) < 0.90:
            continue
        pool.append(r)
    pcds = [r["fcode"] for r in pool]
    def pcol(k): return [r[k] for r in pool]
    P = {}
    P["return_1m"] = grouped_rank(pcds, pcol("r1m"), STYLES)
    P["return_3m"] = grouped_rank(pcds, pcol("r3m"), STYLES)
    P["return_6m"] = grouped_rank(pcds, pcol("r6m"), STYLES)
    P["return_1y"] = grouped_rank(pcds, pcol("annual_1y"), STYLES)
    P["annual_1y"] = P["return_1y"]
    P["annual_3y"] = grouped_rank(pcds, pcol("annual_3y"), STYLES)
    P["return_3y"] = P["annual_3y"]
    P["vol"] = grouped_rank(pcds, pcol("vol_1y"), STYLES, higher_better=False)
    P["mdd"] = grouped_rank(pcds, pcol("mdd_1y"), STYLES, higher_better=False)
    P["sharpe"] = grouped_rank(pcds, pcol("sharpe"), STYLES)
    P["sortino"] = grouped_rank(pcds, pcol("sortino"), STYLES)
    P["calmar"] = grouped_rank(pcds, pcol("calmar"), STYLES)
    P["non_negative"] = grouped_rank(pcds, pcol("non_negative"), STYLES)
    P["vol_3y"] = grouped_rank(pcds, pcol("vol_3y"), STYLES, higher_better=False)
    P["mdd_3y"] = grouped_rank(pcds, pcol("mdd_3y"), STYLES, higher_better=False)
    P["calmar_3y"] = grouped_rank(pcds, pcol("calmar_3y"), STYLES)
    P["sortino_3y"] = grouped_rank(pcds, pcol("sortino_3y"), STYLES)
    P["mdd_5y"] = grouped_rank(pcds, pcol("mdd_5y"), STYLES, higher_better=False)
    P["fee"] = grouped_rank(pcds, pcol("fee"), STYLES, higher_better=False)
    P["scale"] = [50.0]*len(pool)   # 缺 PIT 规模证据，置中性
    for r in pool:
        r["v11_short_core"] = weighted({k: P[k][pcds.index(r["fcode"])] for k in W_SHORT_CORE}, W_SHORT_CORE)
    # 逐行算 composite / formal
    for i, r in enumerate(pool):
        def g(k): return P[k][i]
        short_core = weighted({k: g(k) for k in W_SHORT_CORE}, W_SHORT_CORE)
        long_pcts = {k: g(k) for k in W_LONG_CORE}
        long_core = weighted(long_pcts, W_LONG_CORE, renormalize=True)
        composite = 0.40*short_core + 0.60*long_core
        short_formal = weighted({k: g(k) for k in W_SHORT_FORMAL}, W_SHORT_FORMAL)
        long_formal = weighted({k: g(k) for k in W_LONG_FORMAL}, W_LONG_FORMAL, renormalize=True)
        if (r["cov_3y"] or 0) < 0.60:
            long_formal = 0.0
        formal = 0.45*short_formal + 0.55*long_formal
        r["composite"] = composite
        r["formal"] = formal
    fwd90 = [r["f90"] for r in pool]
    fwd180 = [r["f180"] for r in pool]
    med90 = sorted([x for x in fwd90 if x is not None])[len([x for x in fwd90 if x is not None])//2] if any(fwd90) else None
    med180 = sorted([x for x in fwd180 if x is not None])[len([x for x in fwd180 if x is not None])//2] if any(fwd180) else None

    def stats(sel, label):
        sel = [r for r in sel if r["f90"] is not None or r["f180"] is not None]
        if not sel:
            return {"rule": label, "n": 0}
        f90 = [r["f90"] for r in sel if r["f90"] is not None]
        f180 = [r["f180"] for r in sel if r["f180"] is not None]
        # 月度采样组合回撤
        mdd = None
        months = []
        for m in (30,60,90,120,150,180):
            vals = [pts.get(r["fcode"], {}).get(m) for r in sel]
            vals = [v[1] for v in vals if v]
            if vals:
                months.append(mean(vals))
        if len(months) >= 4:
            peak = months[0]; worst = 0.0
            for v in months:
                peak = max(peak, v)
                worst = min(worst, v/peak - 1.0)
            mdd = worst
        return {"rule": label, "n": len(sel),
                "fwd90_mean": mean(f90) if f90 else None,
                "fwd180_mean": mean(f180) if f180 else None,
                "fwd180_median": sorted(f180)[len(f180)//2] if f180 else None,
                "hit_vs_ew180": (sum(1 for x in f180 if x > med180)/len(f180)) if (f180 and med180 is not None) else None,
                "mdd_monthly": mdd,
                "neg180_share": (sum(1 for x in f180 if x < 0)/len(f180)) if f180 else None}
    out = {"cohort": cohort, "pool_n": len(pool), "rows_n": len(rows),
           "fwd180_coverage": sum(1 for r in pool if r["f180"] is not None)/len(pool),
           "ew_median_180": med180, "rules": []}
    out["rules"].append(stats(pool, "EW_ALL"))
    fee_ok = [r for r in pool if r["fee"] is not None]
    fee_cut = sorted(r["fee"] for r in fee_ok)
    if len(fee_ok) > 50:
        cut = fee_cut[int(len(fee_cut)*0.2)]
        out["rules"].append(stats([r for r in fee_ok if r["fee"] <= cut], "LOWFEE_20PCT"))
    rnd = []
    for seed in (11,23,37,53,71):
        rr = random.Random(seed)
        rnd.append(stats(rr.sample(pool, min(50, len(pool))), "RANDOM_%d" % seed))
    out["rules"].extend(rnd)
    out["rules"].append(stats(sorted(pool, key=lambda r: -(r["sharpe"] or -1e9))[:50], "SIMPLE_SHARPE_TOP50"))
    out["rules"].append(stats(sorted(pool, key=lambda r: -(r["formal"] or -1e9))[:50], "V11_PROXY_TOP50"))
    # IC：v11 formal 与 fwd180
    pair = [(r["formal"], r["f180"]) for r in pool if r["f180"] is not None]
    out["ic_formal_fwd180"] = spearman([p[0] for p in pair], [p[1] for p in pair]) if len(pair) > 30 else None
    pair90 = [(r["formal"], r["f90"]) for r in pool if r["f90"] is not None]
    out["ic_formal_fwd90"] = spearman([p[0] for p in pair90], [p[1] for p in pair90]) if len(pair90) > 30 else None
    RESULT["cohorts"].append(out)
    print(cohort, "pool", len(pool), "rules", len(out["rules"]), flush=True)

# 汇总
ics = [c["ic_formal_fwd180"] for c in RESULT["cohorts"] if c.get("ic_formal_fwd180") is not None]
ics90 = [c["ic_formal_fwd90"] for c in RESULT["cohorts"] if c.get("ic_formal_fwd90") is not None]
RESULT["summary"] = {"n_cohorts": len(RESULT["cohorts"]),
                     "ic180_mean": mean(ics) if ics else None,
                     "ic180_n": len(ics),
                     "ic90_mean": mean(ics90) if ics90 else None}
if ics:
    rnd = random.Random(2026)
    boots = []
    for _ in range(2000):
        s = [ics[rnd.randrange(len(ics))] for _ in ics]
        boots.append(mean(s))
    boots.sort()
    RESULT["summary"]["ic180_ci95"] = [boots[int(0.025*len(boots))], boots[int(0.975*len(boots))]]
# 规则均值
agg = {}
for c in RESULT["cohorts"]:
    for r in c["rules"]:
        a = agg.setdefault(r["rule"], {"fwd180": [], "hit": [], "mdd": [], "n": []})
        if r.get("fwd180_mean") is not None:
            a["fwd180"].append(r["fwd180_mean"])
        if r.get("hit_vs_ew180") is not None:
            a["hit"].append(r["hit_vs_ew180"])
        if r.get("mdd_monthly") is not None:
            a["mdd"].append(r["mdd_monthly"])
        a["n"].append(r["n"])
RESULT["rule_summary"] = {k: {"fwd180_mean": mean(v["fwd180"]) if v["fwd180"] else None,
                              "fwd180_cohorts": len(v["fwd180"]),
                              "hit_mean": mean(v["hit"]) if v["hit"] else None,
                              "mdd_mean": mean(v["mdd"]) if v["mdd"] else None,
                              "n_mean": mean(v["n"]) if v["n"] else None}
                          for k, v in agg.items()}
json.dump(RESULT, open("/out/cohort_study.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(RESULT["summary"], ensure_ascii=False))
print(json.dumps(RESULT["rule_summary"], ensure_ascii=False, indent=1))
