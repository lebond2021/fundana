"""§8.2 追查：榜单选中的非最便宜份额，是否因为更便宜的份额没通过门禁。"""
import json, sqlite3, collections, sys
sys.path.insert(0, "/repo")
from fundana.fees.holding import holding_cost

RUN = "20261210T171730-screen-b1afd9"
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()

fam = collections.defaultdict(list)
for r in c.execute("""SELECT sc.fcode, sc.family_id, sc.class_letter, sc.is_primary,
                             p.recurring_fee_pct, p.max_sub_fee_pct, fm.has_discount
                        FROM fund_share_class sc
                        LEFT JOIN fund_profile p ON p.fcode=sc.fcode
                        LEFT JOIN fund_fee_meta fm ON fm.fcode=sc.fcode"""):
    d = dict(r)
    hc = holding_cost(d["recurring_fee_pct"], d["max_sub_fee_pct"], d["has_discount"], 365)
    d["cost_1y"] = None if hc is None else hc["total_pct"]
    fam[d["family_id"]].append(d)
fam_of = {m["fcode"]: k for k, v in fam.items() for m in v}

dec = {}
for r in c.execute("SELECT fcode, layer_reached, passed, reason_codes_json FROM screen_decision WHERE run_id=?", (RUN,)):
    dec[r["fcode"]] = dict(r)
picks = [dict(r) for r in c.execute("SELECT board, fcode, rank FROM screen_pick WHERE run_id=? ORDER BY board, rank", (RUN,))]

rows = []
for p in picks:
    f = p["fcode"]
    members = [m for m in fam.get(fam_of.get(f), []) if m["cost_1y"] is not None]
    if len(members) < 2:
        continue
    best = min(members, key=lambda m: m["cost_1y"])
    if best["fcode"] == f:
        continue
    gap = round((next(m for m in members if m["fcode"] == f)["cost_1y"]) - best["cost_1y"], 4)
    if gap <= 0:
        continue
    sib = dec.get(best["fcode"])
    rows.append({"board": p["board"], "rank": p["rank"], "chosen": f,
                 "chosen_cost": next(m for m in members if m["fcode"] == f)["cost_1y"],
                 "cheaper": best["fcode"], "cheaper_cost": best["cost_1y"], "gap": gap,
                 "sibling_in_run": sib is not None,
                 "sibling_layer": (sib or {}).get("layer_reached"),
                 "sibling_passed": (sib or {}).get("passed"),
                 "sibling_reasons": (sib or {}).get("reason_codes_json")})
out = {"n": len(rows), "by_board": dict(collections.Counter(r["board"] for r in rows)),
       "sibling_absent": sum(1 for r in rows if not r["sibling_in_run"]),
       "sibling_failed_gate": sum(1 for r in rows if r["sibling_in_run"] and not r["sibling_passed"]),
       "sibling_passed_too": sum(1 for r in rows if r["sibling_in_run"] and r["sibling_passed"]),
       "rows": rows}
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
