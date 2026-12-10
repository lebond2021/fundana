
"""Stage 6.10 P0-3 §6.1/§6.3：非 primary 收益口径的证据等级复核。

VERIFIED_TOTAL_RETURN 的新门槛：字段语义可信 + 需要时点级分红/拆分证据。
库里没有任何基金公司行为事件表 → 凡窗口内存在分红/拆分迹象的基金一律降级为
VENDOR_CONSISTENT（字段自洽但经济等价未证）或 PROXY_ONLY / CONFLICT。
"""
import json, sqlite3, sys
from statistics import median
sys.stdout.reconfigure(encoding="utf-8")
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
CONTRACT = "fundana-risk-2026.12.1"

def nav_rows(fc):
    return list(c.execute("""select nav_date, unit_nav, acc_nav, growth_pct, nav_source, date_evidence
                             from fund_nav_daily where fcode=? order by nav_date""", (fc,)))

def event_tables():
    names = [r[0] for r in c.execute("select name from sqlite_master where type='table'")]
    return [n for n in names if any(k in n for k in ("divid", "split", "action", "corporate", "event"))]

rows = list(c.execute("""select fcode, return_basis, basis_quality, n_obs, return_span_days,
                                annual_dec, mdd_dec, undefined_reasons_json
                         from fund_metric where period_days=365 and formula_contract=?
                         order by return_basis, fcode""", (CONTRACT,)))
out = {"contract": CONTRACT, "generated_at": None, "event_tables": event_tables(),
       "by_basis": {}, "funds": [], "verdicts": {}, "event_day_summary": {}}
for r in rows:
    out["by_basis"][r["return_basis"]] = out["by_basis"].get(r["return_basis"], 0) + 1

for r in rows:
    if r["return_basis"] not in ("accum_proxy", "price_return_proxy", "none"):
        continue
    nr = nav_rows(r["fcode"])
    pairs = []            # (date, implied, reported, unit_delta, acc_delta, acc_over_unit)
    events = []           # 疑似分红/拆分日
    acc_ratio = []
    for i in range(1, len(nr)):
        p, q = nr[i - 1], nr[i]
        if not (p["unit_nav"] and q["unit_nav"]):
            continue
        if q["acc_nav"] and q["unit_nav"]:
            acc_ratio.append(q["acc_nav"] / q["unit_nav"])
        if q["acc_nav"] and p["acc_nav"] and q["growth_pct"] is not None:
            implied = (q["acc_nav"] / p["unit_nav"] - 1.0) * 100.0
            pairs.append((q["nav_date"], implied, q["growth_pct"]))
            du = (q["unit_nav"] / p["unit_nav"] - 1.0) * 100.0
            da = (q["acc_nav"] / p["acc_nav"] - 1.0) * 100.0
            if abs(du - q["growth_pct"]) > 0.05:
                events.append({"date": q["nav_date"], "unit_delta_pct": round(du, 6),
                               "acc_delta_pct": round(da, 6), "reported_pct": q["growth_pct"],
                               "implied_by_acc_pct": round(implied, 6),
                               "unit_nav": q["unit_nav"], "acc_nav": q["acc_nav"]})
    errs = [abs(impl - rep) for _, impl, rep in pairs]
    dirs = sum(1 for _, impl, rep in pairs if (impl > 0) != (rep > 0) and abs(rep) > 1e-9)
    chain_impl = 1.0
    chain_rep = 1.0
    for _, impl, rep in pairs:
        chain_impl *= (1 + impl / 100.0)
        chain_rep *= (1 + rep / 100.0)
    rec = {
        "fcode": r["fcode"], "basis": r["return_basis"], "quality": r["basis_quality"],
        "n_obs": r["n_obs"], "span": r["return_span_days"], "annual": r["annual_dec"],
        "nav_rows": len(nr), "first_nav": nr[0]["nav_date"] if nr else None,
        "last_nav": nr[-1]["nav_date"] if nr else None,
        "rows_with_acc": sum(1 for x in nr if x["acc_nav"] is not None),
        "pairs": len(pairs),
        "median_abs": round(median(errs), 6) if errs else None,
        "max_abs": round(max(errs), 6) if errs else None,
        "direction_diff": dirs,
        "chain_implied_pct": round((chain_impl - 1) * 100, 6),
        "chain_reported_pct": round((chain_rep - 1) * 100, 6),
        "chain_gap_pp": round((chain_impl - chain_rep) * 100, 6),
        "acc_over_unit_min": round(min(acc_ratio), 6) if acc_ratio else None,
        "acc_over_unit_max": round(max(acc_ratio), 6) if acc_ratio else None,
        "event_days": len(events),
        "events": events[:8],
        "date_evidence": sorted({x["date_evidence"] for x in nr if x["date_evidence"]}),
        "sources": sorted({x["nav_source"] for x in nr if x["nav_source"]}),
        "reasons": r["undefined_reasons_json"],
    }
    flat_acc = (rec["acc_over_unit_min"] is not None
                and abs(rec["acc_over_unit_max"] - 1.0) < 1e-9
                and abs(rec["acc_over_unit_min"] - 1.0) < 1e-9)
    if rec["nav_rows"] == 0:
        v, why = "INSUFFICIENT_EVIDENCE", "无净值行"
    elif rec["rows_with_acc"] < 2:
        v, why = "INSUFFICIENT_EVIDENCE", "累计净值不足两点"
    elif rec["pairs"] == 0:
        v, why = "INSUFFICIENT_EVIDENCE", "无供应商自报增长率可交叉验证"
    elif (flat_acc and rec["event_days"] == 0 and (rec["max_abs"] or 0) <= 0.05
          and rec["pairs"] >= 20 and (rec["span"] or 0) >= 180):
        v, why = "VERIFIED_TOTAL_RETURN", "累计=单位净值且无分红拆分迹象，覆盖%d期/%.0f天逐期一致" % (
            rec["pairs"], rec["span"] or 0)
    elif flat_acc and rec["event_days"] == 0 and (rec["max_abs"] or 0) <= 0.05:
        v, why = "VENDOR_CONSISTENT", "字段一致但仅%d期/%.0f天，不足以证明跨完整周期的经济等价" % (
            rec["pairs"], rec["span"] or 0)
    elif rec["event_days"] > 0 and (rec["max_abs"] or 0) > 5.0:
        v, why = "CONFLICT", "事件日单期误差 %.2fpp（>5pp），需事件级披露才能对账" % (rec["max_abs"] or 0)
    elif rec["event_days"] > 0 and (rec["median_abs"] or 0) <= 0.05:
        v, why = ("VENDOR_CONSISTENT",
                  "存在 %d 个分红/拆分迹象日；累计口径与自报增长率一致但缺事件级披露，经济等价未证" % rec["event_days"])
    elif rec["event_days"] > 0:
        v, why = "CONFLICT", "存在 %d 个事件日且累计隐含收益与自报增长率不一致" % rec["event_days"]
    else:
        v, why = "PROXY_ONLY", "无事件证据但字段仅弱一致，只能用累计口径代理"
    rec["verdict"], rec["why"] = v, why
    out["funds"].append(rec)
    agg = out["verdicts"].setdefault(v, {"n": 0, "basis": {}})
    agg["n"] += 1
    agg["basis"][rec["basis"]] = agg["basis"].get(rec["basis"], 0) + 1

# 47 只 accum_proxy 的成立/首笔/跨度口径核查
acc = [f for f in out["funds"] if f["basis"] == "accum_proxy"]
out["accum_proxy_claims"] = {
    "n": len(acc),
    "first_nav_after_20261023": sum(1 for f in acc if (f["first_nav"] or "9999") > "2026-10-23"),
    "first_nav_min": min((f["first_nav"] for f in acc if f["first_nav"]), default=None),
    "first_nav_max": max((f["first_nav"] for f in acc if f["first_nav"]), default=None),
    "span_min": min((f["span"] for f in acc if f["span"] is not None), default=None),
    "span_max": max((f["span"] for f in acc if f["span"] is not None), default=None),
    "span_gt_120": sum(1 for f in acc if (f["span"] or 0) > 120),
    "samples": [{"fcode": f["fcode"], "first_nav": f["first_nav"], "last_nav": f["last_nav"],
                 "span": f["span"], "nav_rows": f["nav_rows"], "n_obs": f["n_obs"],
                 "annual": f["annual"], "verdict": f["verdict"]} for f in acc[:15]],
}
json.dump(out, sys.stdout, ensure_ascii=False)