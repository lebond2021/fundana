
"""Stage 6.12 P1-6：9 类风格分层抽样（30–50 只/类），证据可追溯、冲突不凭名称裁定。

只读：file:/app/var/db/fundana.db?mode=ro
输出：stdout JSON（外层脚本落盘 audit/2026-12-api-audit/stage612/classification_sample.json）
"""
import json, sqlite3, statistics, math

DB = "file:/app/var/db/fundana.db?mode=ro"
STYLES = ["bond_convertible","bond_secondary_enhanced","bond_primary_enhanced","bond_short",
          "bond_index","bond_rate","bond_credit","bond_cash_enhanced","bond_pure"]
PER_STYLE = 40

c = sqlite3.connect(DB, uri=True)
c.row_factory = sqlite3.Row

def rows(sql, args=()):
    return [dict(r) for r in c.execute(sql, args)]

def has_table(t):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone() is not None

def bond_kind(name, stored):
    n = name or ""
    if "转债" in n: return "convertible"
    if stored == "convertible": return "convertible"
    if stored == "rate": return "rate"
    return "credit"

def latest_period(fcode):
    r = c.execute("SELECT MAX(report_period) FROM fund_holding_bond WHERE fcode=?", (fcode,)).fetchone()
    return r[0] if r and r[0] else None

def holding_mix(fcode):
    per = latest_period(fcode)
    if not per: return None
    hs = rows("SELECT bond_name, pct_nav, bond_class FROM fund_holding_bond WHERE fcode=? AND report_period=?", (fcode, per))
    tot = sum(max(0.0, h["pct_nav"] or 0) for h in hs) or 0.0
    mix = {"convertible":0.0,"rate":0.0,"credit":0.0}
    for h in hs:
        w = max(0.0, h["pct_nav"] or 0)
        mix[bond_kind(h["bond_name"], h["bond_class"])] += w
    if tot > 0:
        mix = {k: round(v/tot*100, 2) for k,v in mix.items()}
    return {"report_period": per, "rows": len(hs), "weight_sum": round(tot,2), "mix_pct": mix}

def vol_250(fcode):
    vals = [r[0] for r in c.execute(
        "SELECT unit_nav FROM fund_nav_daily WHERE fcode=? AND unit_nav IS NOT NULL ORDER BY nav_date DESC LIMIT 251", (fcode,))]
    if len(vals) < 60: return None, len(vals)
    vals.reverse()
    rets = []
    for a,b in zip(vals, vals[1:]):
        if a and a > 0 and b and b > 0:
            rets.append(b/a - 1.0)
    if len(rets) < 30: return None, len(vals)
    m = statistics.fmean(rets)
    var = sum((x-m)**2 for x in rets)/(len(rets)-1)
    return round(math.sqrt(var)*math.sqrt(244)*100, 3), len(vals)

out = {}
for st in STYLES:
    pool = rows("SELECT f.fcode, f.name, f.type_text, f.type_group, s.confidence, s.evidence_json "
                "FROM fund_style s JOIN fund f ON f.fcode=s.fcode WHERE s.style_code=? ORDER BY f.fcode", (st,))
    n = len(pool)
    step = max(1, n // PER_STYLE)
    picked = pool[::step][:PER_STYLE]
    items = []
    for p in picked:
        mix = holding_mix(p["fcode"])
        v, npts = vol_250(p["fcode"])
        ev = {}
        try: ev = json.loads(p["evidence_json"] or "{}")
        except Exception: ev = {}
        conflict = []
        if mix:
            m = mix["mix_pct"]
            if st in ("bond_pure","bond_rate","bond_credit","bond_short","bond_cash_enhanced") and m["convertible"] >= 30:
                conflict.append("holdings_convertible_ge30")
            if st == "bond_convertible" and m["convertible"] < 10:
                conflict.append("holdings_convertible_lt10")
            if st == "bond_rate" and m["credit"] >= 80:
                conflict.append("holdings_credit_ge80")
        if v is None:
            conflict.append("nav_points_insufficient")
        items.append({
            "fcode": p["fcode"], "name": p["name"], "type_text": p["type_text"], "type_group": p["type_group"],
            "style_confidence": p["confidence"], "classifier_evidence": {k: ev.get(k) for k in ("basis","reasons","signals","scores") if k in ev},
            "holdings": mix, "vol_250d_pct": v, "nav_points": npts, "conflicts": conflict,
        })
    vols = [i["vol_250d_pct"] for i in items if i["vol_250d_pct"] is not None]
    out[st] = {
        "pool_size": n, "sampled": len(items), "stride": step,
        "conflict_counts": {
            "holdings_convertible_ge30": sum("holdings_convertible_ge30" in i["conflicts"] for i in items),
            "holdings_convertible_lt10": sum("holdings_convertible_lt10" in i["conflicts"] for i in items),
            "holdings_credit_ge80": sum("holdings_credit_ge80" in i["conflicts"] for i in items),
            "nav_points_insufficient": sum("nav_points_insufficient" in i["conflicts"] for i in items),
        },
        "vol_median_pct": round(statistics.median(vols),3) if vols else None,
        "vol_p10_p90": ([round(sorted(vols)[int(0.1*(len(vols)-1))],3), round(sorted(vols)[int(0.9*(len(vols)-1))],3)] if len(vols)>=5 else None),
        "items": items,
    }

print(json.dumps({"generated_at":"2026-12-11","per_style_cap":PER_STYLE,"styles":out}, ensure_ascii=False))
