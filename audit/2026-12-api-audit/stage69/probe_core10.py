"""Stage 6.9 §8.5：Core10 严格子集（B）与现行独立池（A）研究（只读）。

A = gen97 实际 core10（独立候选池 + 风格限额 + 相关性罚分）
B = 只从 gen97 core 成员中，用同一套约束（风格限额/公司上限/家族上限/相关性罚分）
    重新贪心选 10 只
C 不单独构造：C 即"取消父子关系"的方案，需业务决策，不在本轮量化。
"""
import json, sqlite3, math, itertools, collections

RUN = "20261210T171730-screen-b1afd9"
MIN_OBS = 40
STYLE_CAPS = {"bond_short": 2, "bond_credit": 2, "bond_rate": 1, "bond_index": 1}
ENHANCED = ("bond_primary_enhanced", "bond_secondary_enhanced")
CORR_PENALTY = 50.0
MAX_PAIR_CORR = 0.85
QUOTA = 10
COMPANY_CAP = 2
LOOKBACK = 400

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()

def picks(board):
    return [dict(r) for r in c.execute(
        "SELECT fcode, rank, formal_score, rank_score FROM screen_pick"
        " WHERE run_id=? AND board=? ORDER BY rank", (RUN, board))]

A = picks("bond_core10")
CORE = picks("bond_core")
core_codes = [r["fcode"] for r in CORE]
a_codes = [r["fcode"] for r in A]
out = {"a_n": len(A), "core_n": len(CORE),
       "a_not_in_core": [f for f in a_codes if f not in core_codes],
       "core_not_in_a": [f for f in core_codes if f not in a_codes][:20]}

meta = {}
for r in c.execute("""SELECT f.fcode, s.style_code, f.company_name,
                             (SELECT family_id FROM fund_share_class WHERE fcode=f.fcode) fam
                        FROM fund f LEFT JOIN fund_style s ON s.fcode=f.fcode"""):
    meta[r["fcode"]] = dict(r)

def series(codes):
    out = {}
    for code in codes:
        rows = c.execute("""SELECT nav_date, growth_pct FROM fund_nav_daily
                             WHERE fcode=? AND growth_pct IS NOT NULL
                             ORDER BY nav_date DESC LIMIT ?""", (code, LOOKBACK)).fetchall()
        out[code] = {d: v for d, v in rows}
    return out

def corr(x, y):
    common = sorted(set(x) & set(y))
    if len(common) < MIN_OBS:
        return None
    xs = [x[d] for d in common]; ys = [y[d] for d in common]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    sxx = sum((a - mx) ** 2 for a in xs); syy = sum((b - my) ** 2 for b in ys)
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / math.sqrt(sxx * syy)

def effective_bets(codes, ser):
    n = len(codes)
    if n < 2:
        return None
    M = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    miss = 0
    for i in range(n):
        for j in range(i + 1, n):
            r = corr(ser[codes[i]], ser[codes[j]])
            if r is None:
                miss += 1
                r = 0.0
            M[i][j] = M[j][i] = r
    # 幂迭代求最大特征值
    v = [1.0 / math.sqrt(n)] * n
    lam = 0.0
    for _ in range(200):
        w = [sum(M[i][j] * v[j] for j in range(n)) for i in range(n)]
        nrm = math.sqrt(sum(x * x for x in w))
        if nrm <= 0:
            break
        v = [x / nrm for x in w]
        lam = nrm
    pairs = [M[i][j] for i in range(n) for j in range(i + 1, n)]
    return {"avg_pair_corr": round(sum(pairs) / len(pairs), 4) if pairs else None,
            "max_pair_corr": round(max(pairs), 4) if pairs else None,
            "pc1_share": round(lam / n, 4),
            "effective_bets": round(n / (lam if lam else 1), 3),
            "missing_pairs": miss}

def portfolio_stats(codes, ser):
    common = None
    for code in codes:
        ds = set(ser[code])
        common = ds if common is None else (common & ds)
    if not common or len(common) < 60:
        return None
    ds = sorted(common)
    rets = []
    for d in ds:
        rets.append(sum((ser[code][d] or 0.0) / 100.0 for code in codes) / len(codes))
    eq = 1.0
    peak = 1.0; mdd = 0.0
    for r in rets:
        eq *= (1 + r)
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
    n = len(rets)
    mean = sum(rets) / n
    sd = math.sqrt(sum((r - mean) ** 2 for r in rets) / (n - 1))
    ann = eq ** (365.25 / max(1, n)) - 1
    return {"days": n, "ann_return": round(ann * 100, 3),
            "ann_vol": round(sd * math.sqrt(252) * 100, 3),
            "mdd": round(mdd * 100, 3),
            "sharpe_rf0": round(ann / (sd * math.sqrt(252)) if sd else 0, 3)}

ser = series(list(set(core_codes) | set(a_codes)))

def describe(codes, label):
    styles = collections.Counter(meta.get(f, {}).get("style_code") for f in codes)
    comps = collections.Counter(meta.get(f, {}).get("company_name") for f in codes)
    fams = collections.Counter(meta.get(f, {}).get("fam") for f in codes)
    score = {r["fcode"]: r for r in A + CORE}
    return {"label": label, "n": len(codes), "codes": codes,
            "styles": dict(styles),
            "max_company": max(comps.values()) if comps else 0,
            "max_family": max(fams.values()) if fams else 0,
            "mean_rank_score": round(sum((score[f]["rank_score"] or 0) for f in codes if f in score) / max(1, len(codes)), 3),
            "mean_formal": round(sum((score[f]["formal_score"] or 0) for f in codes if f in score) / max(1, len(codes)), 3),
            **effective_bets(codes, ser), "portfolio": portfolio_stats(codes, ser)}

out["A"] = describe(a_codes, "A_current_core10")

# B：只在 core 成员上重跑同一贪心
core_rank = {r["fcode"]: r["rank_score"] or 0.0 for r in CORE}
core_formal = {r["fcode"]: r["formal_score"] or 0.0 for r in CORE}
remaining = list(core_codes)
kept, style_seen, fam_seen, comp_seen = [], collections.Counter(), set(), collections.Counter()
n_enh = 0
while len(kept) < QUOTA and remaining:
    best = None
    for idx, code in enumerate(remaining):
        st = meta.get(code, {}).get("style_code")
        cap = STYLE_CAPS.get(st)
        if cap is not None and style_seen.get(st, 0) >= cap:
            continue
        if st in ENHANCED and n_enh >= 0:
            continue
        fam = meta.get(code, {}).get("fam") or code
        comp = meta.get(code, {}).get("company_name") or ""
        if fam in fam_seen:
            continue
        if comp and comp_seen.get(comp, 0) >= COMPANY_CAP:
            continue
        mx = 0.0
        for prev in kept:
            rho = corr(ser[code], ser[prev])
            if rho is not None and rho > mx:
                mx = rho
        if mx > MAX_PAIR_CORR:
            continue
        val = core_rank[code] - CORR_PENALTY * mx
        if best is None or val > best[0]:
            best = (val, idx, code, st, fam, comp)
    if best is None:
        break
    _, idx, code, st, fam, comp = best
    fam_seen.add(fam)
    if comp:
        comp_seen[comp] += 1
    style_seen[st] += 1
    if st in ENHANCED:
        n_enh += 1
    kept.append(code)
    remaining.pop(idx)
out["B"] = describe(kept, "B_core_subset")
out["B_minus_A"] = {"only_in_B": [f for f in kept if f not in a_codes],
                    "only_in_A": [f for f in a_codes if f not in kept]}
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
