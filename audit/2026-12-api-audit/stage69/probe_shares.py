"""Stage 6.9 §8.2：份额/家族关系、份额费率差、榜单是否选了最便宜份额（只读）。"""
import json, sqlite3, collections, sys
sys.path.insert(0, "/repo")
from fundana.fees.holding import holding_cost

RUN = "20261210T171730-screen-b1afd9"
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()

fam = collections.defaultdict(list)
for r in c.execute("""SELECT sc.fcode, sc.family_id, sc.class_letter, sc.is_primary,
                             p.recurring_fee_pct, p.max_sub_fee_pct, p.mgr_fee_pct,
                             p.trust_fee_pct, p.sales_fee_pct, fm.has_discount
                        FROM fund_share_class sc
                        LEFT JOIN fund_profile p ON p.fcode=sc.fcode
                        LEFT JOIN fund_fee_meta fm ON fm.fcode=sc.fcode"""):
    d = dict(r)
    hc = holding_cost(d["recurring_fee_pct"], d["max_sub_fee_pct"], d["has_discount"], 365)
    d["cost_1y"] = None if hc is None else hc["total_pct"]
    fam[d["family_id"]].append(d)

multi = {k: v for k, v in fam.items() if len(v) >= 2}
out = {"families": len(fam), "multi_share_families": len(multi),
       "funds": sum(len(v) for v in fam.values()),
       "share_size_dist": dict(collections.Counter(len(v) for v in fam.values()))}

# 份额间成本差
spreads = []
no_cost = 0
cheapest_is_primary = 0
cheapest_letter = collections.Counter()
for k, members in multi.items():
    cs = [m for m in members if m["cost_1y"] is not None]
    if len(cs) < 2:
        no_cost += 1
        continue
    costs = [m["cost_1y"] for m in cs]
    spreads.append(round(max(costs) - min(costs), 4))
    best = min(cs, key=lambda m: m["cost_1y"])
    if best["is_primary"]:
        cheapest_is_primary += 1
    cheapest_letter[best["class_letter"] or "none"] += 1
spreads.sort()
def q(v, p):
    if not v: return None
    k = (len(v) - 1) * p; f = int(k); hi = min(f + 1, len(v) - 1)
    return round(v[f] + (v[hi] - v[f]) * (k - f), 4)
out["cost_spread"] = {"n": len(spreads), "families_without_full_fee": no_cost,
                      "q10": q(spreads, 0.1), "q50": q(spreads, 0.5), "q90": q(spreads, 0.9),
                      "max": spreads[-1] if spreads else None,
                      "n_gt_0_5pct": sum(1 for s in spreads if s > 0.5),
                      "n_gt_1_0pct": sum(1 for s in spreads if s > 1.0),
                      "cheapest_is_primary": cheapest_is_primary,
                      "cheapest_class_letter": dict(cheapest_letter)}
out["class_letters"] = dict(collections.Counter(
    (m["class_letter"] or "none") for v in fam.values() for m in v).most_common(10))

# 榜单成员是否为家族内最便宜份额
picks = [dict(r) for r in c.execute(
    "SELECT board, fcode, rank FROM screen_pick WHERE run_id=? ORDER BY board, rank", (RUN,))]
fam_of = {m["fcode"]: k for k, v in fam.items() for m in v}
by_code = {m["fcode"]: m for v in fam.values() for m in v}
board_share = collections.defaultdict(lambda: {"n": 0, "not_cheapest": 0, "no_cost": 0,
                                              "examples": []})
for p in picks:
    f = p["fcode"]; members = fam.get(fam_of.get(f), [])
    cs = [m for m in members if m["cost_1y"] is not None]
    b = board_share[p["board"]]
    b["n"] += 1
    if len(cs) < 2:
        b["no_cost"] += 1
        continue
    best = min(cs, key=lambda m: m["cost_1y"])
    if best["fcode"] != f:
        b["not_cheapest"] += 1
        if len(b["examples"]) < 6:
            b["examples"].append({"fcode": f, "chosen_cost": by_code[f]["cost_1y"],
                                  "best": best["fcode"], "best_cost": best["cost_1y"],
                                  "gap": round((by_code[f]["cost_1y"] or 0) - best["cost_1y"], 4)})
out["board_share_choice"] = dict(board_share)

# 同一家族是否跨榜重复出现
fam_boards = collections.defaultdict(set)
for p in picks:
    fam_boards[fam_of.get(p["fcode"])].add(p["board"])
dup = {k: sorted(v) for k, v in fam_boards.items() if len(v) > 1}
out["families_on_multiple_boards"] = {"n": len(dup), "top": dict(list(dup.items())[:8])}
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
