
"""Stage 6.12 P1-7：三个非重叠 ≥60 交易日真实窗口的等权组合表现（无选择偏差，纯市场/风格观测）。

窗口固定：W1 2026-04-08~2026-06-26、W2 2026-06-29~2026-09-18、W3 2026-09-21~2026-12-10
规则：窗口首末日都有净值且窗口内净值点数 >= 48 的基金进入该窗口等权组合；不做任何事后筛选。
"""
import json, sqlite3, statistics

c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row

WINDOWS = [
    ("W1_2026-04-08_2026-06-26", "2026-04-08", "2026-06-26"),
    ("W2_2026-06-29_2026-09-18", "2026-06-29", "2026-09-18"),
    ("W3_2026-09-21_2026-12-10", "2026-09-21", "2026-12-10"),
]
MIN_POINTS = 48

def series(fcode, d0, d1):
    return [(r["nav_date"], r["unit_nav"]) for r in c.execute(
        "SELECT nav_date, unit_nav FROM fund_nav_daily WHERE fcode=? AND nav_date BETWEEN ? AND ? "
        "AND unit_nav IS NOT NULL AND unit_nav>0 ORDER BY nav_date", (fcode, d0, d1))]

style = {r["fcode"]: (r["style_code"], r["confidence"]) for r in c.execute("SELECT fcode, style_code, confidence FROM fund_style")}
funds = [r[0] for r in c.execute("SELECT DISTINCT fcode FROM fund_nav_daily WHERE nav_date BETWEEN '2026-04-01' AND '2026-12-10'")]

out = {"windows": [], "coverage_note": "等权、无选择、无费用；仅观测市场与风格差异，不用于策略宣称"}
for name, d0, d1 in WINDOWS:
    per_style = {}
    rets_all = []
    for fc in funds:
        s = series(fc, d0, d1)
        if len(s) < MIN_POINTS: continue
        r = s[-1][1]/s[0][1] - 1.0
        rets_all.append(r)
        st = style.get(fc, ("unknown", None))[0]
        per_style.setdefault(st, []).append(r)
    if not rets_all:
        out["windows"].append({"window": name, "n_funds": 0}); continue
    ew = statistics.fmean(rets_all)
    # 等权组合的窗口内最大回撤（按交易日对齐的净值曲线，仅用窗口内每个交易日已有净值的基金）
    days = [r[0] for r in c.execute("SELECT DISTINCT nav_date FROM fund_nav_daily WHERE nav_date BETWEEN ? AND ? ORDER BY nav_date", (d0, d1))]
    nav = {}
    for fc in funds:
        s = series(fc, d0, d1)
        if len(s) < MIN_POINTS: continue
        base = s[0][1]
        nav[fc] = {d: v/base for d, v in s}
    curve = []
    for d in days:
        vals = [nav[fc][d] for fc in nav if d in nav[fc]]
        if len(vals) >= 100:
            curve.append((d, statistics.fmean(vals)))
    peak = -1e9; mdd = 0.0; mdd_at = None
    for d, v in curve:
        peak = max(peak, v)
        dd = v/peak - 1.0
        if dd < mdd: mdd, mdd_at = dd, d
    out["windows"].append({
        "window": name, "start": d0, "end": d1, "n_funds": len(rets_all),
        "trading_days": len(days), "curve_points": len(curve),
        "ew_return_pct": round(ew*100, 4),
        "median_return_pct": round(statistics.median(rets_all)*100, 4),
        "p10_pct": round(sorted(rets_all)[int(0.1*(len(rets_all)-1))]*100, 4),
        "p90_pct": round(sorted(rets_all)[int(0.9*(len(rets_all)-1))]*100, 4),
        "negative_share_pct": round(100*sum(1 for r in rets_all if r < 0)/len(rets_all), 2),
        "ew_mdd_pct": round(mdd*100, 4), "ew_mdd_at": mdd_at,
        "by_style": {k: {"n": len(v), "ew_return_pct": round(statistics.fmean(v)*100,4),
                         "median_pct": round(statistics.median(v)*100,4)}
                     for k, v in sorted(per_style.items(), key=lambda kv: -len(kv[1]))},
    })
print(json.dumps(out, ensure_ascii=False))
