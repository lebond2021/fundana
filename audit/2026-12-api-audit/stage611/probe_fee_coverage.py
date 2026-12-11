
import sqlite3, json
from collections import defaultdict
from fundana.fees import holding
from fundana.fees.model import Tier, pick_redemption
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
tiers = defaultdict(list)
for r in c.execute("SELECT fcode, tier_no, days_lo, days_hi, rate_pct FROM fund_fee_tier WHERE kind='redemption' ORDER BY tier_no"):
    tiers[r[0]].append({"days_lo": r[1] if False else r[2], "days_hi": r[3], "rate_pct": r[4]})
prof = set(r[0] for r in c.execute("SELECT fcode FROM fund_profile WHERE recurring_fee_pct IS NOT NULL"))
H = (30, 90, 180, 365, 1095, 1825)
known = {h: 0 for h in H}
no_table = 0
pos365 = 0
mismatch = []
for (fc, meta) in c.execute("SELECT fcode, redemption_1y_pct FROM fund_fee_meta"):
    t = tiers.get(fc) or []
    calc = holding.redemption_rate(t or None, 365)
    if meta is None and calc is None: continue
    if (meta is None) != (calc is None) or (meta is not None and calc is not None and abs(meta - calc) > 1e-9):
        mismatch.append({"fcode": fc, "meta": meta, "tier_based": calc})
for fc in prof:
    t = tiers.get(fc) or []
    if not t: no_table += 1
    for h in H:
        if holding.redemption_rate(t or None, h) is not None: known[h] += 1
    r365 = holding.redemption_rate(t or None, 365)
    if r365 and r365 > 0: pos365 += 1
print(json.dumps({"funds_with_fee_profile": len(prof), "no_tier_table": no_table,
  "known_ratio": {str(h): round(known[h]/max(1,len(prof)), 4) for h in H},
  "known_count": {str(h): known[h] for h in H},
  "fee_positive_at_365_tier_based": pos365,
  "meta_pos_at_365": c.execute("SELECT COUNT(*) FROM fund_fee_meta WHERE redemption_1y_pct>0").fetchone()[0],
  "meta_vs_tier_mismatch": len(mismatch), "mismatch_sample": mismatch[:8],
  "events": c.execute("SELECT COUNT(*) FROM fund_corporate_action").fetchone()[0],
  "event_dup_funds": c.execute("SELECT COUNT(DISTINCT fcode) FROM fund_corporate_action").fetchone()[0]}, ensure_ascii=False, indent=1))
