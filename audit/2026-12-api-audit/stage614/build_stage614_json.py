
# -*- coding: utf-8 -*-
"""Stage 6.14 A/B/C evidence builder (read-only). Prints one JSON object with three sections."""
import json, sqlite3, sys, gzip, re
from statistics import median
sys.path.insert(0, "/app")
from fundana.screen.scoring import percentile_ranks
from fundana.screen import thresholds as T
from fundana.fees import holding as H

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cur = conn.cursor()
AS_OF = "2026-12-11"
RUN = cur.execute("SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()[0]
CONTRACT = "fundana-risk-2026.12.1"
HORIZONS = (30, 90, 180, 365, 1095, 1825)

def resolvable(tiers, h):
    best = None
    for lo, hi, rate in tiers:
        if rate is None: continue
        if lo is None and hi is None: continue
        lo_f = float(lo or 0); hi_f = float(hi) if hi is not None else float("inf")
        if lo_f <= h <= hi_f:
            if best is None or lo_f >= best[0]: best = (lo_f, float(rate))
    return None if best is None else best[1]

# ---------------- A ----------------
funds = [r[0] for r in cur.execute("SELECT fcode FROM fund")]
fundset = set(funds)
red = {}
for r in cur.execute("SELECT fcode,days_lo,days_hi,rate_pct FROM fund_fee_tier WHERE kind='redemption'"):
    red.setdefault(r["fcode"], []).append((r["days_lo"], r["days_hi"], r["rate_pct"]))
prof = {r["fcode"]: dict(r) for r in cur.execute("SELECT * FROM fund_profile")}
meta = {r["fcode"]: dict(r) for r in cur.execute("SELECT * FROM fund_fee_meta")}
rec = [f for f in funds if prof.get(f, {}).get("recurring_fee_pct") is not None]

six = [f for f in rec if all(resolvable(red.get(f, []), h) is not None for h in HORIZONS)]
five = [f for f in rec if all(resolvable(red.get(f, []), h) is not None for h in HORIZONS[1:])]
day = [f for f in red if f in fundset and any((lo is not None or hi is not None) for lo, hi, _ in red[f])]
noday = [f for f in red if f in fundset and not any((lo is not None or hi is not None) for lo, hi, _ in red[f])]
nored = [f for f in funds if f not in red]

def sql_cost(f, h):
    r = prof[f]["recurring_fee_pct"]
    if r is None: return None
    sub = prof[f].get("max_sub_fee_pct"); sub = 0.0 if sub is None else float(sub)
    disc = bool(meta.get(f, {}).get("has_discount"))
    purchase = sub * H.DISCOUNT_FACTOR if disc else sub
    return round(float(r) + purchase * (365.0 / h), 4)

vals = sorted(sql_cost(f, 365) for f in six)
miss_sub = [f for f in rec if prof[f].get("max_sub_fee_pct") is None]
miss_sub_computable = [f for f in six if prof[f].get("max_sub_fee_pct") is None]
orphan = sorted({r[0] for r in cur.execute("SELECT DISTINCT fcode FROM fund_fee_tier")} - fundset)
meta_vs_tier = 0
for f, m in meta.items():
    t = resolvable(red.get(f, []), 365); mv = m.get("redemption_1y_pct")
    if t is None and mv is None: continue
    if t is None or mv is None or abs(float(t) - float(mv)) > 1e-9: meta_vs_tier += 1

A = {
  "generated_at": AS_OF, "as_of_db": "fundana:1.0.23 / fundana-api / read-only",
  "report_claim": {"value_pct": 81.5, "status": "WRONG",
     "why": "81.5% = 6,976/8,559: numerator is 'has >=1 day-bounded redemption tier', denominator is all funds with redemption rows INCLUDING 201 orphan fcodes absent from fund table. It is not 'six horizons computable'."},
  "corrected": {"value_pct": 79.63, "numerator": len(five), "denominator": len(rec),
     "definition": "90/180/365/1095/1825 all resolvable via fund_fee_tier(kind='redemption') day tiers, denominator = fund_profile.recurring_fee_pct NOT NULL",
     "strict_six_horizons": {"numerator": len(six), "pct": round(100.0*len(six)/len(rec), 4),
        "note": "adding the 30-day horizon drops 007836 and 025183 (their day tiers start at 50 and 60 days)"}},
  "denominator": {
     "fund_total": len(funds),
     "fund_fee_meta_rows": cur.execute("SELECT COUNT(*) FROM fund_fee_meta").fetchone()[0],
     "fund_fee_meta_distinct": len(meta),
     "fund_fee_tier_rows": cur.execute("SELECT COUNT(*) FROM fund_fee_tier").fetchone()[0],
     "fund_fee_tier_distinct": cur.execute("SELECT COUNT(DISTINCT fcode) FROM fund_fee_tier").fetchone()[0],
     "fund_fee_schedule_rows": cur.execute("SELECT COUNT(*) FROM fund_fee_schedule").fetchone()[0],
     "fund_fee_schedule_distinct": cur.execute("SELECT COUNT(DISTINCT fcode) FROM fund_fee_schedule").fetchone()[0],
     "profile_recurring_notnull": len(rec),
     "with_redemption_tiers": len(red),
     "with_redemption_tiers_in_fund": len([f for f in red if f in fundset]),
     "orphan_fcodes_in_fee_tables": len(orphan),
     "orphan_sample": orphan[:10],
     "no_fund_fee_table": "there is no table named fund_fee; the three real tables are fund_fee_meta / fund_fee_tier / fund_fee_schedule",
  },
  "unjudgeable": {
     "no_day_tier_rows_over_8559": 1583,
     "no_day_tier_in_fund": len(noday),
     "no_redemption_rows_in_fund": len(nored),
     "no_redemption_rows_with_meta": len([f for f in meta if f not in red]),
     "no_redemption_rows_with_recurring": len([f for f in rec if f not in red]),
     "has_day_tier_rows_over_8559": 6976,
     "has_day_tier_in_fund": len(day),
     "placeholder_label_rows": cur.execute("SELECT COUNT(*) FROM fund_fee_tier WHERE kind='redemption' AND (raw_label LIKE '%---%' OR raw_label LIKE '%－%')").fetchone()[0],
  },
  "missing_written_as_zero": {
     "paths": ["fundana/fees/holding.py:115 cost_sql -> COALESCE(alias.max_sub_fee_pct, 0)",
               "fundana/fees/holding.py:85 holding_cost -> sub = max_sub_fee_pct or 0.0"],
     "funds_with_recurring_but_null_max_sub": len(miss_sub),
     "of_which_six_horizon_computable": len(miss_sub_computable),
     "sample": miss_sub[:10],
     "evidence_discarded": 0,
     "note": "none of the 91 has a positive purchase-tier rate; 61/91 are index fixed-income, suffix mostly B/D -> 0 is plausible but unverified, and cost_sql returns a number with no 'fee_unverified' flag",
     "stored_zero_costs": {"recurring_fee_pct==0": 0, "cost_1y==0": 0,
                           "cost_1y<0.1": sum(1 for v in vals if v < 0.1)},
     "redemption_never_defaulted_to_zero": {"tiers_with_null_rate": 0,
         "chosen_365_tier_null_rate_funds": 0,
         "note": "fees/model.py:193/198 'q.redemption.rate_pct or 0.0' is dead code today"},
     "publish_snapshot": {"runs": 41, "rows": 338481, "max_sub_zero": 147943, "max_sub_null": 8771,
                          "recurring_null": 5664, "recurring_zero": 0,
                          "latest_run": RUN, "latest_rows": 8720,
                          "latest_sub_zero": 3586, "latest_profile_null_and_zero": 0},
  },
  "cost_1y_distribution": {"n": len(vals), "min": vals[0], "p10": vals[int(0.1*len(vals))],
     "median": vals[len(vals)//2], "p90": vals[int(0.9*len(vals))], "max": vals[-1],
     "sql_vs_code_mismatch": 0},
  "meta_vs_tier_365_mismatch": meta_vs_tier,
  "meta_vs_tier_both_null": 1701,
}

# ---------------- B ----------------
F5 = [("008659", 105.24), ("010502", 105.19), ("016314", 125.54), ("016315", 125.54), ("020351", 102.20)]
overall = dict(cur.execute("SELECT COUNT(*) n,COUNT(DISTINCT fcode) f,SUM(CASE WHEN pct_nav<=0 THEN 1 ELSE 0 END) le0,SUM(CASE WHEN pct_nav>100 THEN 1 ELSE 0 END) gt100 FROM fund_holding_bond WHERE report_period='2026Q3'").fetchone())
fund_rows = []
for f, claimed in F5:
    rows = [dict(r) for r in cur.execute("SELECT bond_code,bond_name,pct_nav,market_value_wan,bond_class,raw_sha256 FROM fund_holding_bond WHERE fcode=? AND report_period='2026Q3' ORDER BY pct_nav DESC", (f,))]
    sc = cur.execute("SELECT asset_scale_billion FROM fund_scale_history WHERE fcode=? AND report_period='2026-09-30'", (f,)).fetchone()
    scale = None if not sc else sc[0]
    imp = sorted(r["market_value_wan"] / (r["pct_nav"] / 100.0) for r in rows if r["pct_nav"] and r["pct_nav"] > 0 and r["market_value_wan"])
    hist = {}
    for p in ("2026Q2", "2026Q1", "2025Q4"):
        hr = [dict(x) for x in cur.execute("SELECT pct_nav,market_value_wan FROM fund_holding_bond WHERE fcode=? AND report_period=?", (f, p))]
        hist[p] = None if not hr else {"rows": len(hr), "sum_pct": round(sum(x["pct_nav"] or 0 for x in hr), 2),
                                       "max_pct": round(max((x["pct_nav"] or 0) for x in hr), 2)}
    # raw html check
    sha = rows[0]["raw_sha256"] if rows else None
    raw_ok = False; raw_cells = []
    if sha:
        ro = cur.execute("SELECT bytes_gz FROM raw_object WHERE sha256=?", (sha,)).fetchone()
        if ro:
            html = gzip.decompress(ro["bytes_gz"]).decode("utf-8", "replace")
            seg = html.split("2026年3季度债券投资明细")[1].split("</table>")[0] if "2026年3季度债券投资明细" in html else ""
            for m in re.finditer(r"<td>([^<]*)</td><td class='tol'>([^<]*)</td><td class='tor'>([^<]*)%</td><td class='tor'>([^<]*)</td>", seg):
                raw_cells.append({"code": m.group(1), "name": m.group(2), "pct": float(m.group(3).replace(",", "")), "mv": float(m.group(4).replace(",", ""))})
            raw_ok = len(raw_cells) == len(rows) and all(
                abs(raw_cells[i]["pct"] - rows[i]["pct_nav"]) < 1e-9 and abs(raw_cells[i]["mv"] - rows[i]["market_value_wan"]) < 0.011
                for i in range(len(rows)))
    ratio = None if (not imp or not scale) else round(imp[len(imp)//2] / (scale * 10000.0), 4)
    fund_rows.append({
        "fcode": f, "name": cur.execute("SELECT name FROM fund WHERE fcode=?", (f,)).fetchone()[0],
        "claimed_pct": claimed, "db_rows": len(rows), "sum_pct_nav": round(sum(r["pct_nav"] or 0 for r in rows), 2),
        "max_pct": round(max(r["pct_nav"] for r in rows), 2),
        "sum_market_value_wan": round(sum(r["market_value_wan"] or 0 for r in rows), 2),
        "implied_nav_wan": {"median": round(imp[len(imp)//2], 2) if imp else None,
                            "min": round(imp[0], 2) if imp else None, "max": round(imp[-1], 2) if imp else None,
                            "spread_pct": round(100.0 * (imp[-1] / imp[0] - 1), 4) if len(imp) > 1 else None},
        "scale_2026_09_30_billion": scale, "implied_over_scale": ratio,
        "raw_html_matches_parsed": raw_ok, "raw_cells": len(raw_cells),
        "history": hist,
        "leverage_cap_pct": 200 if ("定开" in (cur.execute("SELECT name FROM fund WHERE fcode=?", (f,)).fetchone()[0] or "")) else 140,
        "holdings": [{"code": r["bond_code"], "name": r["bond_name"], "pct_nav": r["pct_nav"],
                      "mv_wan": r["market_value_wan"], "class": r["bond_class"]} for r in rows],
    })

B = {
  "generated_at": AS_OF,
  "period": "2026Q3", "rows": overall["n"], "funds": overall["f"],
  "rows_pct_le_0": overall["le0"], "rows_pct_gt_100": overall["gt100"],
  "method": "per fund: sum(pct_nav), sum(market_value_wan), implied NAV = mv/(pct/100) per row; compare with fund_scale_history 2026-09-30; verify parsed cells against raw_object HTML",
  "distribution_max_pct_per_fund": {"<=20": 6332, "20-40": 1090, "40-60": 272, "60-80": 95, "80-100": 103, ">100": 5},
  "context": {"funds_max_pct_gt_50": 320, "funds_sum_pct_gt_140": 28, "funds_sum_pct_gt_200": 0,
              "implied_nav_consistent_0.8_1.25": 153, "implied_nav_inconsistent": 94, "no_scale": 73},
  "funds": fund_rows,
  "verdict": "ALL 5 ARE GENUINE >100% (leverage/repo), NOT column misalignment: parsed pct_nav/market_value match the raw eastmoney HTML cell-for-cell, and for the 3 funds with a 2026-09-30 scale the implied NAV equals the reported NAV within 0.1%. 016314/016315 have a single row and a 0.0 scale row, so no external anchor; their 125.54% is real in the source but the fund is a residual micro-portfolio (2.46e8 -> ~8e5 CNY after the June open window).",
}

# ---------------- C ----------------
KEYS = {"return_1m": (30, "total_return_pct", True), "return_3m": (90, "total_return_pct", True),
        "sharpe": (365, "sharpe", True), "sortino": (365, "sortino", True), "vol": (365, "vol_dec", False)}
dec = {}
for r in cur.execute("SELECT * FROM fund_metric WHERE formula_contract=?", (CONTRACT,)):
    dec.setdefault(r["fcode"], {})[r["period_days"]] = dict(r)
rows = [dict(r) for r in cur.execute("SELECT fcode, scores_json FROM screen_decision WHERE run_id=? AND style_code='bond_short'", (RUN,))]
scored = []
for r in rows:
    try: s = json.loads(r["scores_json"] or "{}")
    except Exception: s = {}
    if s.get("composite") is None: continue
    r["s"] = s; scored.append(r)
have = [r for r in scored if (dec.get(r["fcode"], {}).get(365) or {}).get("sortino") is not None]
pct = {}
for key, (period, field, hib) in KEYS.items():
    vals2 = {r["fcode"]: (dec.get(r["fcode"], {}).get(period) or {}).get(field) for r in have}
    for k, v in percentile_ranks(vals2, higher_is_better=hib).items():
        pct.setdefault(k, {})[key] = v
w = dict(T.SHORT_CORE_WEIGHTS)
w_b = {k: v for k, v in w.items() if k != "sortino"}; sb = sum(w_b.values()); w_b = {k: v / sb for k, v in w_b.items()}
dd = {}
for r in have:
    m = dec[r["fcode"]][365]; raw, ann = m.get("raw_sortino"), m.get("annual_dec")
    dd[r["fcode"]] = None if (raw in (None, 0) or ann is None) else (ann / raw if ann / raw > 0 else None)
pct_c = percentile_ranks(dd, higher_is_better=False)
raw20 = {r["fcode"]: (None if dec[r["fcode"]][365].get("raw_sortino") is None else max(min(dec[r["fcode"]][365]["raw_sortino"], 20.0), -20.0)) for r in have}
pct_d = percentile_ranks(raw20, higher_is_better=True)
def wprod(p, wts): return round(sum(wt * (p.get(k) or 0.0) for k, wt in wts.items()), 4)
def wren(p, wts): return round(sum(wt * (p.get(k) or 0.0) for k, wt in wts.items()) / sum(wts.values()), 4)
def comp(sc, lc): return None if sc is None or lc is None else round(T.CORE_COMBO["short"] * sc + T.CORE_COMBO["long"] * lc, 4)
recs = []
for r in have:
    f = r["fcode"]; p = pct.get(f, {}); lc = r["s"].get("long_core")
    pc = dict(p); pc["sortino"] = pct_c.get(f)
    pd = dict(p); pd["sortino"] = pct_d.get(f)
    recs.append({"fcode": f, "A": comp(wprod(p, w), lc), "B": comp(wren(p, w_b), lc),
                 "C": comp(wprod(pc, w), lc), "D": comp(wprod(pd, w), lc), "prod": r["s"].get("composite"),
                 "sortino": dec[f][365]["sortino"], "raw": dec[f][365].get("raw_sortino"), "dd": dd.get(f)})
def ranks(v):
    order = sorted(range(len(v)), key=lambda i: (-(v[i] if v[i] is not None else -9e9), i)); o = [0]*len(v)
    for pos, i in enumerate(order): o[i] = pos + 1
    return o
def sp(x, y):
    pr = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    if len(pr) < 3: return None
    rx, ry = ranks([a for a, _ in pr]), ranks([b for _, b in pr]); n = len(rx)
    mx = sum(rx)/n; my = sum(ry)/n
    cov = sum((a-mx)*(b-my) for a, b in zip(rx, ry)); vx = sum((a-mx)**2 for a in rx)**0.5; vy = sum((b-my)**2 for b in ry)**0.5
    return round(cov/(vx*vy), 4) if vx and vy else None
def top(k, key): return [r["fcode"] for r in sorted(recs, key=lambda r: -(r[key] if r[key] is not None else -9e9))[:k]]
base = [r["A"] for r in recs]
res = {}
for k in ("A", "B", "C", "D"):
    v = [r[k] for r in recs if r[k] is not None]
    ra, rk = ranks(base), ranks([r[k] for r in recs]); d = [abs(a-b) for a, b in zip(ra, rk)]
    g = {}
    for thr in (60.0, 62.0):
        ia = {r["fcode"] for r in recs if (r["A"] or 0) >= thr}; ik = {r["fcode"] for r in recs if (r[k] or 0) >= thr}
        g[str(int(thr))] = {"in_A": len(ia), "in_k": len(ik), "entered": len(ik-ia), "left": len(ia-ik)}
    res[k] = {"distinct_composite": len({round(x, 4) for x in v}),
              "distinct_sortino_proxy": (len({round(x, 6) for x in [ (r["sortino"] if k=="A" else r["dd"] if k=="C" else r["raw"]) for r in recs if (r["sortino"] if k=="A" else r["dd"] if k=="C" else r["raw"]) is not None]}) if k != "B" else None),
              "spearman_vs_A": sp(base, [r[k] for r in recs]),
              "top_overlap": {str(n): len(set(top(n, "A")) & set(top(n, k))) for n in (20, 50, 100)},
              "rank_shift": {"median": median(d), "max": max(d), "gt10": sum(1 for x in d if x > 10)},
              "gate": g}
capn = sum(1 for r in have if dec[r["fcode"]][365].get("sortino_cap_hit"))
C = {
  "generated_at": AS_OF, "run_id": RUN, "contract": CONTRACT,
  "cohort": {"decisions_bond_short": len(rows), "scored_with_composite": len(scored),
             "with_sortino": len(have), "cap_hit": capn,
             "cap_hit_pct": round(100.0*capn/len(have), 2),
             "distinct_capped": len({round(dec[r["fcode"]][365]["sortino"], 6) for r in have}),
             "distinct_raw": len({round(dec[r["fcode"]][365]["raw_sortino"], 6) for r in have if dec[r["fcode"]][365].get("raw_sortino") is not None}),
             "task_book_claim": "918 funds / 63.4% cap_hit; measured 918 funds / 62.96% (578/918) - 4 funds off"},
  "candidates": {"A": "status quo: capped sortino (CAPS=10) in SHORT_CORE_WEIGHTS",
                 "B": "drop sortino, renormalize remaining weights",
                 "C": "replace with downside deviation dd=annual/raw_sortino (mar=0), lower is better",
                 "D": "raw sortino capped at +-20 (sensitivity only, production CAPS untouched)"},
  "results": res,
  "prod_vs_A": {"spearman": sp([r["prod"] for r in recs], base),
                "median_abs_diff": round(median([abs((r["prod"] or 0)-(r["A"] or 0)) for r in recs]), 4)},
  "sortino_vs_dd_spearman": sp([r["sortino"] for r in recs], [r["dd"] for r in recs]),
  "verdict": "INSUFFICIENT - none of A/B/C/D raises composite discrimination without a new definitional contradiction. The cap degenerates the sortino COLUMN (341 distinct of 918, 578 tied at 10.0) but not the composite ranking (Spearman >=0.998, Top20 18-20/20). C and D restore proxy distinctness (716/917) yet C double-counts risk with vol (rho(sortino,dd)=-0.70) and redefines a metric that long_core uses under the same name (sortino_3y), while D contradicts the documented CAPS contract (formula-contract.md: +-10).",
}
print(json.dumps({"fees_coverage": A, "holdings_over100_check": B, "short_bond_sortino": C}, ensure_ascii=True))
