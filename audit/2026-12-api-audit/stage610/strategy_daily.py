"""Stage 6.10 §12.5：日频组合回撤研究（替代月度采样口径）。

口径：
- 成员来自 fund_metric_snapshot 季末快照（PIT 仅意味着"快照存在"，不是当时可见）；
- 只用 acc_nav（累计净值）计算组合路径，缺 acc_nav 的成员剔除；买入持有，不调仓；
- 组合净值 = 成员归一化净值的等权均值；要求当日 >=80% 成员有观测才记点；
- 同时给出"单基金日频回撤均值"与"组合实际日频回撤"，二者不混用；
- 费用用当前 fund_profile.recurring_fee_pct（非 PIT），仅用于 LOWFEE 规则。
"""
from __future__ import annotations
import json, random, sqlite3, sys
from datetime import date, timedelta
from statistics import mean

sys.stdout.reconfigure(encoding="utf-8")
DB = "file:/app/var/db/fundana.db?mode=ro"
conn = sqlite3.connect(DB, uri=True)
conn.row_factory = sqlite3.Row
COHORTS = ["2024-03-31","2024-06-30","2024-09-30","2024-12-31","2025-03-31",
           "2025-06-30","2025-09-30","2025-12-31","2026-03-31","2026-06-30"]
HOLD = 180
TOP_N = 50

def snapshot(as_of):
    out = {}
    for r in conn.execute("select * from fund_metric_snapshot where as_of=?", (as_of,)):
        out.setdefault(r["fcode"], {})[int(r["period_days"])] = dict(r)
    return out

def fee_map():
    m = {}
    for r in conn.execute("select fcode, recurring_fee_pct from fund_profile"):
        if r["recurring_fee_pct"] is not None:
            m[r["fcode"]] = float(r["recurring_fee_pct"])
    return m

def daily_paths(codes, start, end):
    """{code: [(date, acc_nav)]}，窗口内按日期升序。"""
    out = {}
    marks = ",".join("?" * len(codes))
    sql = ("select fcode, nav_date, acc_nav from fund_nav_daily where fcode in (%s)"
           " and nav_date between ? and ? and acc_nav is not null and acc_nav>0"
           " order by fcode, nav_date") % marks
    for r in conn.execute(sql, (*codes, start, end)):
        out.setdefault(r["fcode"], []).append((r["nav_date"], float(r["acc_nav"])))
    return out

def mdd_of(series):
    peak, worst = None, 0.0
    for v in series:
        peak = v if peak is None else max(peak, v)
        worst = min(worst, v / peak - 1.0)
    return worst

def portfolio(series_map, min_share=0.8):
    """等权买入持有组合的日频净值序列与成员覆盖统计。"""
    dates = sorted({d for rows in series_map.values() for d, _ in rows})
    base = {c: rows[0][1] for c, rows in series_map.items() if rows}
    idx = {c: {d: v for d, v in rows} for c, rows in series_map.items()}
    last = {}
    nav, cover = [], []
    for d in dates:
        vals = []
        for c, b in base.items():
            v = idx[c].get(d)
            if v is not None:
                last[c] = v
            cur = last.get(c)
            if cur is not None:
                vals.append(cur / b)
        share = len(vals) / max(1, len(base))
        if share >= min_share and vals:
            nav.append(mean(vals))
            cover.append(share)
    return nav, (mean(cover) if cover else 0.0)

def run(cohort):
    c0 = date.fromisoformat(cohort)
    end = (c0 + timedelta(days=HOLD + 5)).isoformat()
    snap = snapshot(cohort)
    fees = fee_map()
    pool = []
    for code, periods in snap.items():
        m = periods.get(365)
        if not m or m.get("sharpe") is None:
            continue
        pool.append({"fcode": code, "sharpe": m.get("sharpe"),
                     "fee": fees.get(code)})
    if not pool:
        return None
    rules = {"EW_ALL": [r["fcode"] for r in pool]}
    sharpe_sorted = sorted(pool, key=lambda r: -(r["sharpe"] or -1e9))
    rules["SIMPLE_SHARPE_TOP50"] = [r["fcode"] for r in sharpe_sorted[:TOP_N]]
    fee_ok = sorted([r for r in pool if r["fee"] is not None], key=lambda r: r["fee"])
    if len(fee_ok) >= TOP_N:
        rules["LOWFEE_TOP50"] = [r["fcode"] for r in fee_ok[:TOP_N]]
    for seed in (11, 23, 37, 53, 71):
        rules["RANDOM_%d" % seed] = random.Random(seed).sample(
            [r["fcode"] for r in pool], min(TOP_N, len(pool)))
    all_codes = sorted({c for v in rules.values() for c in v})
    paths = daily_paths(all_codes, cohort, end)
    out = {"cohort": cohort, "pool_n": len(pool), "window": [cohort, end], "rules": []}
    for name, codes in rules.items():
        sub = {c: paths[c] for c in codes if paths.get(c)}
        if len(sub) < 5:
            out["rules"].append({"rule": name, "n": len(sub), "note": "series_missing"})
            continue
        nav, cover = portfolio(sub)
        if len(nav) < 20:
            out["rules"].append({"rule": name, "n": len(sub), "note": "too_few_days",
                                 "days": len(nav)})
            continue
        member_mdd = [mdd_of([v / rows[0][1] for _, v in rows]) for rows in sub.values()]
        out["rules"].append({
            "rule": name, "n": len(sub), "days": len(nav), "coverage_mean": round(cover, 4),
            "mdd_daily": round(mdd_of(nav), 6),
            "member_mdd_mean": round(mean(member_mdd), 6),
            "total_return_pct": round((nav[-1] / nav[0] - 1.0) * 100, 4),
        })
    return out

RESULT = {"cohorts": [], "params": {"hold_days": HOLD, "top_n": TOP_N,
                                   "min_member_share": 0.8, "source": "acc_nav",
                                   "note": "日频买入持有等权组合，未扣交易成本"}}
for c in COHORTS:
    got = run(c)
    if got:
        RESULT["cohorts"].append(got)
        print(c, "pool", got["pool_n"], "rules", len(got["rules"]), flush=True)
agg = {}
for c in RESULT["cohorts"]:
    for r in c["rules"]:
        if r.get("mdd_daily") is None:
            continue
        a = agg.setdefault(r["rule"], {"mdd": [], "member": [], "ret": [], "n": [], "days": []})
        a["mdd"].append(r["mdd_daily"])
        a["member"].append(r["member_mdd_mean"])
        a["ret"].append(r["total_return_pct"])
        a["n"].append(r["n"])
        a["days"].append(r["days"])
RESULT["rule_summary"] = {k: {
    "mdd_daily_mean": round(mean(v["mdd"]), 6),
    "mdd_daily_worst": round(min(v["mdd"]), 6),
    "member_mdd_mean": round(mean(v["member"]), 6),
    "ret_mean_pct": round(mean(v["ret"]), 4),
    "n_mean": round(mean(v["n"]), 1),
    "days_mean": round(mean(v["days"]), 1),
    "cohorts": len(v["mdd"]),
} for k, v in agg.items()}
json.dump(RESULT, open("/out/strategy_daily.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print(json.dumps(RESULT["rule_summary"], ensure_ascii=False, indent=1))