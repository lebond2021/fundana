
import sqlite3, json
from collections import Counter
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
cur="20261209T073753-screen-a6bbca"; prev="20261204T213226-screen-238bb0"
ENH={"bond_primary_enhanced","bond_secondary_enhanced","bond_convertible"}
rows=q("SELECT fcode, layer_reached, style_code, reason_codes_json, scores_json, thresholds_json FROM screen_decision WHERE run_id=?",(cur,))
enh=[r for r in rows if r["style_code"] in ENH]
print("enhanced candidates:", len(enh), "layers:", Counter(r["layer_reached"] for r in enh))
rc=Counter()
for r in enh:
    for x in json.loads(r["reason_codes_json"] or "[]"): rc[x]+=1
print("enh reasons:", rc.most_common(8))
# positive missing check via screen_run_input metric_json
mi=q("SELECT metric_json, metric_flags_json FROM screen_run_input WHERE run_id=? LIMIT 3",(cur,))
print("metric_json sample keys:", sorted(json.loads(mi[0]["metric_json"] or "{}").keys())[:30] if mi else None)
print("flags sample:", (mi[0]["metric_flags_json"] or "")[:200] if mi else None)
print("== long: 5y coverage among L9 passers ==")
c5=[]
for r in rows:
    if r["layer_reached"]!="L9": continue
    sc=json.loads(r["scores_json"] or "{}"); cov=sc.get("coverage") or {}
    c5.append((r["fcode"], cov.get("coverage_ratio_5y"), cov.get("has_5y_annual"), r["style_code"]))
print("L9 n", len(c5), " with cov5>=0.6:", sum(1 for x in c5 if (x[1] or 0)>=0.6), " has5y:", sum(1 for x in c5 if x[2]))
print("cov5 sample:", sorted([x[1] for x in c5 if x[1] is not None])[-8:])
print("== prev long members: what happened this run ==")
prevlong=[r["fcode"] for r in q("SELECT fcode FROM screen_pick WHERE run_id=? AND board='bond_long'",(prev,))]
by={r["fcode"]:r for r in rows}
for fc in prevlong:
    r=by.get(fc)
    if not r: print(fc,"absent"); continue
    sc=json.loads(r["scores_json"] or "{}"); cov=sc.get("coverage") or {}
    print(fc, r["layer_reached"], r["style_code"], json.loads(r["reason_codes_json"] or "[]")[:3], "cov5", cov.get("coverage_ratio_5y"), "has5y", cov.get("has_5y_annual"))
print("== prev enhanced members: current state ==")
prevenh=[r["fcode"] for r in q("SELECT fcode FROM screen_pick WHERE run_id=? AND board='bond_enhanced'",(prev,))]
for fc in prevenh[:12]:
    r=by.get(fc)
    if not r: print(fc,"absent"); continue
    print(fc, r["layer_reached"], r["style_code"], json.loads(r["reason_codes_json"] or "[]")[:4])
