# -*- coding: utf-8 -*-
"""P1-1 持仓集中度解析错误对风险门禁的实际影响（2026Q3，只读）。"""
import json, statistics as st, sqlite3
from collections import defaultdict

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
PERIOD = "2026Q3"
RUN = "20261210T171730-screen-b1afd9"

rows = conn.execute("""SELECT fcode, bond_code, bond_name, pct_nav, market_value_wan, bond_class
                        FROM fund_holding_bond WHERE report_period=? AND pct_nav IS NOT NULL""",
                    (PERIOD,)).fetchall()
by = defaultdict(list)
for r in rows:
    by[r["fcode"]].append(r)
styles = {r["fcode"]: r["style_code"] for r in conn.execute("SELECT fcode, style_code FROM fund_style")}

# 生产 run 中被风险门挡住的实际数量
blocked = conn.execute("""SELECT COUNT(*) n FROM screen_decision
   WHERE run_id=? AND layer_reached='L8R'""", (RUN,)).fetchone()["n"]
risk_reasons = defaultdict(int)
for r in conn.execute("SELECT reason_codes_json FROM screen_decision WHERE run_id=? AND layer_reached='L8R'", (RUN,)):
    for x in json.loads(r["reason_codes_json"] or "[]"):
        risk_reasons[x] += 1

def grade(top1, top10, rate_like, enhanced):
    if rate_like:
        b1, b10 = 60.0, 120.0
    elif enhanced:
        b1, b10 = 35.0, 95.0
    else:
        b1, b10 = 25.0, 90.0
    return "block" if (top1 > b1 or top10 > b10) else "pass"

res = {"period": PERIOD, "run_id": RUN, "production_blocked_L8R": blocked,
       "risk_reasons": dict(sorted(risk_reasons.items(), key=lambda kv: -kv[1])[:10])}
flips = defaultdict(int)
examples = []
checked = 0
for fcode, items in by.items():
    usable = [r for r in items if r["pct_nav"] is not None and r["market_value_wan"] and r["market_value_wan"] > 0]
    if len(usable) < 3:
        continue
    implied = [r["market_value_wan"] / (r["pct_nav"] / 100.0) for r in usable if r["pct_nav"] > 0]
    if len(implied) < 3:
        continue
    med = st.median(implied)
    if med <= 0:
        continue
    checked += 1
    raw_p = sorted((r["pct_nav"] for r in usable), reverse=True)
    clean_p = sorted((r["market_value_wan"] / med * 100.0 for r in usable), reverse=True)
    style = styles.get(fcode) or ""
    rate_pct = sum(r["pct_nav"] or 0 for r in usable if r["bond_class"] == "rate")
    credit_pct = sum(r["pct_nav"] or 0 for r in usable if r["bond_class"] == "credit")
    rate_like = style in ("bond_rate", "bond_index") or (rate_pct >= 85 and credit_pct <= 10)
    enhanced = style in ("bond_primary_enhanced", "bond_secondary_enhanced", "bond_convertible")
    g_raw = grade(raw_p[0], sum(raw_p[:10]), rate_like, enhanced)
    g_clean = grade(clean_p[0], sum(clean_p[:10]), rate_like, enhanced)
    key = "%s->%s" % (g_raw, g_clean)
    flips[key] += 1
    if g_raw != g_clean and len(examples) < 12:
        examples.append({"fcode": fcode, "style": style, "rate_like": rate_like,
                         "raw_top1": round(raw_p[0], 2), "clean_top1": round(clean_p[0], 2),
                         "raw_top10": round(sum(raw_p[:10]), 2), "clean_top10": round(sum(clean_p[:10]), 2),
                         "grade_raw": g_raw, "grade_clean": g_clean})
res.update({"funds_checked": checked, "grade_flips": dict(flips), "examples": examples})
print(json.dumps(res, ensure_ascii=False, indent=1))
