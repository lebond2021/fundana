
import sqlite3, json, statistics
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, args=()):
    return conn.execute(sql, args).fetchall()
run = "20261209T073753-screen-a6bbca"

# reconstruct dyn_mother candidates
layers_ok = ("L6C","L6E","L7","L8","L8R","L9")
rows = q("SELECT fcode, layer_reached, style_code, scores_json, thresholds_json, reason_codes_json FROM screen_decision WHERE run_id=?", (run,))
ENH = {"bond_enhanced_primary","bond_enhanced_secondary","bond_convertible"}
mom = []
for r in rows:
    if r["layer_reached"] not in layers_ok: continue
    if (r["style_code"] or "") in ENH: continue
    try: sc = json.loads(r["scores_json"] or "{}")
    except Exception: sc = {}
    c = sc.get("composite")
    if c is None: continue
    mom.append((r["fcode"], float(c), r["style_code"]))
print("dyn_mother reconstructed n =", len(mom))
vals = sorted(x[1] for x in mom)
def quant(a, p):
    if not a: return None
    k = (len(a)-1)*p; f=int(k); c=min(f+1,len(a)-1); return a[f]+(a[c]-a[f])*(k-f)
print("raw q70 =", round(quant(vals,0.70),4), " raw q55 =", round(quant(vals,0.55),4))
lo = quant(vals,0.05); hi = quant(vals,0.95)
w = sorted(min(max(v,lo),hi) for v in vals)
print("winsor bounds", round(lo,4), round(hi,4), "winsor q70 =", round(quant(w,0.70),4))

# fixed-blocked fund with composite in (55.3, 62) failing composite only
cands = []
for r in rows:
    if r["layer_reached"] != "L6C": continue
    try: rs = json.loads(r["reason_codes_json"] or "[]")
    except Exception: rs = []
    try: sc = json.loads(r["scores_json"] or "{}")
    except Exception: sc = {}
    c = sc.get("composite")
    if c is None: continue
    c = float(c)
    if 55.3 < c < 62.0 and rs == ["composite:below_min"]:
        cands.append((c, r["fcode"], r["style_code"]))
cands.sort(reverse=True)
print("=== fixed-blocked, composite in (55.3,62), ONLY composite failed: n=", len(cands))
for c in cands[:12]: print(round(c[0],4), c[1], c[2])
print("=== same but any composite fail in band: n=", len(cands))
