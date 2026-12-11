
# -*- coding: utf-8 -*-
"""Stage 6.14 A: fee coverage (read-only). ASCII output only."""
import sqlite3, json, sys
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cur = conn.cursor()

HORIZONS = (30, 90, 180, 365, 1095, 1825)

def resolvable(tiers, h):
    best = None
    for lo, hi, rate in tiers:
        if rate is None:
            continue
        if lo is None and hi is None:
            continue
        lo_f = float(lo or 0)
        hi_f = float(hi) if hi is not None else float("inf")
        if lo_f <= h <= hi_f:
            if best is None or lo_f >= best[0]:
                best = (lo_f, float(rate))
    return None if best is None else best[1]

# redemption tiers per fund
red = {}
for r in cur.execute("SELECT fcode, days_lo, days_hi, rate_pct FROM fund_fee_tier WHERE kind='redemption'"):
    red.setdefault(r["fcode"], []).append((r["days_lo"], r["days_hi"], r["rate_pct"]))

pur = {}
for r in cur.execute("SELECT fcode, tier_no, amount_lo_cny, amount_hi_cny, rate_pct, fixed_cny FROM fund_fee_tier WHERE kind='purchase' ORDER BY fcode, tier_no"):
    pur.setdefault(r["fcode"], []).append(r)

meta = {r["fcode"]: dict(r) for r in cur.execute("SELECT * FROM fund_fee_meta")}
prof = {r["fcode"]: dict(r) for r in cur.execute("SELECT * FROM fund_profile")}
all_funds = [r[0] for r in cur.execute("SELECT fcode FROM fund")]

with_meta = sorted(meta)
with_profile_recurring = [f for f in all_funds if prof.get(f, {}).get("recurring_fee_pct") is not None]

out = {}
out["denominator"] = {
    "fund_total": len(all_funds),
    "fund_fee_meta_rows": cur.execute("SELECT COUNT(*) FROM fund_fee_meta").fetchone()[0],
    "fund_fee_meta_distinct_funds": len(with_meta),
    "fund_fee_tier_rows": cur.execute("SELECT COUNT(*) FROM fund_fee_tier").fetchone()[0],
    "fund_fee_tier_distinct_funds": cur.execute("SELECT COUNT(DISTINCT fcode) FROM fund_fee_tier").fetchone()[0],
    "fund_fee_schedule_rows": cur.execute("SELECT COUNT(*) FROM fund_fee_schedule").fetchone()[0],
    "fund_profile_recurring_notnull": len(with_profile_recurring),
    "fund_with_redemption_tiers": len(red),
    "fund_with_purchase_tiers": len(pur),
}

# per-horizon resolvability among profile-recurring funds
per_h = {}
for h in HORIZONS:
    n = sum(1 for f in with_profile_recurring if resolvable(red.get(f, []), h) is not None)
    per_h[str(h)] = n
out["resolvable_by_horizon"] = per_h

six = [f for f in with_profile_recurring if all(resolvable(red.get(f, []), h) is not None for h in HORIZONS)]
out["computable_six_horizons"] = {
    "count": len(six),
    "denominator": len(with_profile_recurring),
    "pct": round(100.0 * len(six) / len(with_profile_recurring), 4),
}
# same over funds that have any redemption tier (8559)
six_tier = [f for f in red if all(resolvable(red.get(f, []), h) is not None for h in HORIZONS)]
out["computable_six_over_tier_funds"] = {"count": len(six_tier), "denominator": len(red),
                                         "pct": round(100.0 * len(six_tier) / len(red), 4)}

# no-day-tier classification
def has_day_tier(tiers):
    for lo, hi, rate in tiers:
        if lo is not None or hi is not None:
            return True
    return False

no_day = [f for f in red if not has_day_tier(red[f])]
out["no_day_tier"] = {
    "count_over_tier_funds": len(no_day),
    "funds_with_redemption_rows": len(red),
    "funds_without_any_redemption_rows_all_fund": len(all_funds) - len(red),
    "funds_without_any_redemption_rows_with_meta": len(with_meta) - len([f for f in with_meta if f in red]),
    "funds_without_any_redemption_rows_profile_recurring": len(with_profile_recurring) - len([f for f in with_profile_recurring if f in red]),
    "sample": no_day[:8],
}
with_day = [f for f in red if has_day_tier(red[f])]
out["with_day_tier"] = {"count": len(with_day), "sample": with_day[:5]}

# '---' placeholder detection in raw_label of redemption tiers
ph = cur.execute("SELECT COUNT(*) FROM fund_fee_tier WHERE kind='redemption' AND (raw_label LIKE '%---%' OR raw_label LIKE '%－%')").fetchone()[0]
out["placeholder_label_redemption_rows"] = ph

# ---- missing fee defaulted to 0 ----
miss_sub = [f for f in with_profile_recurring if prof[f].get("max_sub_fee_pct") is None]
out["missing_max_sub_fee"] = {
    "profile_recurring_funds_with_null_max_sub": len(miss_sub),
    "note": "cost_sql uses COALESCE(fp.max_sub_fee_pct,0) -> purchase fee treated as 0",
    "sample": miss_sub[:10],
}
miss_disc = [f for f in with_profile_recurring if meta.get(f) is None or meta[f].get("has_discount") is None]
out["missing_has_discount"] = {"count": len(miss_disc), "sample": miss_disc[:10]}

# recurring fee exactly 0.0
zero_rec = [f for f in with_profile_recurring if float(prof[f]["recurring_fee_pct"]) == 0.0]
zero_rec_allzero = [f for f in zero_rec if (prof[f].get("mgr_fee_pct") or 0) == 0 and (prof[f].get("trust_fee_pct") or 0) == 0 and (prof[f].get("sales_fee_pct") or 0) == 0]
out["recurring_zero"] = {
    "count": len(zero_rec),
    "of_which_all_three_components_zero": len(zero_rec_allzero),
    "sample": zero_rec[:10],
}

# purchase fee missing but redemption resolvable at 365 (i.e. cost_1y = recurring only)
no_sub_365 = [f for f in six if prof[f].get("max_sub_fee_pct") is None]
out["computable_but_zero_purchase_fee"] = {"count": len(no_sub_365), "sample": no_sub_365[:10]}

# cost_1y simulated via code path (holding_cost) vs sql path
sys.path.insert(0, "/app")
from fundana.fees import holding as H
def sql_cost(f, h):
    r = prof[f]["recurring_fee_pct"]
    if r is None:
        return None
    sub = prof[f].get("max_sub_fee_pct")
    sub = 0.0 if sub is None else float(sub)
    disc = bool(meta.get(f, {}).get("has_discount"))
    purchase = sub * 0.1 if disc else sub
    return round(float(r) + purchase * (365.0 / h), 4)

def code_cost(f, h):
    row = H.holding_cost(prof[f]["recurring_fee_pct"], prof[f].get("max_sub_fee_pct"),
                         meta.get(f, {}).get("has_discount"), h,
                         redemption_pct=resolvable(red.get(f, []), h))
    return None if row is None else row["total_pct"]

diff = []
eq0 = 0
for f in six:
    a, b = sql_cost(f, 365), code_cost(f, 365)
    if a != b:
        diff.append((f, a, b))
    if a == 0.0:
        eq0 += 1
out["sql_vs_code_365"] = {"n": len(six), "mismatch": len(diff), "sample": diff[:5], "cost_1y_exactly_zero": eq0}

# distribution of cost_1y
vals = sorted(sql_cost(f, 365) for f in six)
import statistics
out["cost_1y_distribution"] = {"n": len(vals), "min": vals[0], "p10": vals[int(0.1*len(vals))],
                               "median": vals[len(vals)//2], "p90": vals[int(0.9*len(vals))], "max": vals[-1],
                               "n_zero": sum(1 for v in vals if v == 0.0),
                               "n_lt_0.1": sum(1 for v in vals if v < 0.1)}
print(json.dumps(out, ensure_ascii=True, indent=1))
