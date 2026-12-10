
"""Stage 6.9 §5.1/§5.4/§6.3：非 primary 收益口径逐只核验 + 跨缺口结构 + 零回撤分类。"""
from __future__ import annotations
import json, sqlite3, sys
from statistics import median, mean
sys.stdout.reconfigure(encoding="utf-8")
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
CONTRACT = "fundana-risk-2026.12.1"

# ---------- §5.1 逐只核验 ----------
rows = list(c.execute("""
 select m.fcode, m.return_basis, m.basis_quality, m.n_obs, m.return_span_days,
        m.annual_dec, m.undefined_reasons_json, f.name, f.type_text
 from fund_metric m left join fund f on f.fcode=m.fcode
 where m.period_days=365 and m.formula_contract=?
 order by m.return_basis, m.fcode""", (CONTRACT,)))
out = {"contract": CONTRACT, "total": len(rows), "by_basis": {}, "funds": []}
for r in rows:
    out["by_basis"][r["return_basis"]] = out["by_basis"].get(r["return_basis"], 0) + 1

def nav_rows(fcode):
    return list(c.execute("select nav_date, unit_nav, acc_nav, growth_pct, nav_source, date_evidence "
                          "from fund_nav_daily where fcode=? order by nav_date", (fcode,)))

checks = []
for r in rows:
    if r["return_basis"] not in ("accum_proxy", "price_return_proxy", "none"):
        continue
    nr = nav_rows(r["fcode"])
    with_g = [x for x in nr if x["growth_pct"] is not None]
    with_acc = [x for x in nr if x["acc_nav"] is not None]
    diffs = []
    for i in range(1, len(nr)):
        p, q = nr[i-1], nr[i]
        if not (p["unit_nav"] and q["unit_nav"] and q["acc_nav"] and p["acc_nav"]):
            continue
        if q["growth_pct"] is None:
            continue
        implied = (q["acc_nav"] / p["unit_nav"] - 1.0) * 100.0
        diffs.append(abs(implied - q["growth_pct"]))
    rec = {
        "fcode": r["fcode"], "name": r["name"], "type_text": r["type_text"],
        "basis": r["return_basis"], "basis_quality": r["basis_quality"],
        "n_obs": r["n_obs"], "span": r["return_span_days"], "annual": r["annual_dec"],
        "nav_rows": len(nr), "rows_with_growth": len(with_g),
        "rows_with_acc": len(with_acc),
        "acc_vs_growth_pairs": len(diffs),
        "acc_vs_growth_median_abs": round(median(diffs), 6) if diffs else None,
        "acc_vs_growth_max_abs": round(max(diffs), 6) if diffs else None,
        "reasons": r["undefined_reasons_json"],
        "first_nav": nr[0]["nav_date"] if nr else None,
        "last_nav": nr[-1]["nav_date"] if nr else None,
        "sources": sorted({x["nav_source"] for x in nr if x["nav_source"]}),
    }
    # 判定
    if rec["nav_rows"] == 0:
        rec["verdict"] = "INSUFFICIENT_EVIDENCE"
        rec["why"] = "无净值行"
    elif rec["rows_with_acc"] < 2:
        rec["verdict"] = "INSUFFICIENT_EVIDENCE"
        rec["why"] = "累计净值不足两点，无法构造收益序列"
    elif rec["acc_vs_growth_pairs"] >= 5 and (rec["acc_vs_growth_median_abs"] or 0) <= 0.05:
        rec["verdict"] = "VERIFIED_TOTAL_RETURN"
        rec["why"] = ("累计净值隐含日收益与供应商自报日增长率一致（中位绝对差<=0.05pp），"
                      "累计口径可作总收益使用")
    elif rec["acc_vs_growth_pairs"] >= 5:
        rec["verdict"] = "CONFLICT"
        rec["why"] = "累计净值隐含日收益与自报日增长率不一致，需人工核对分红/拆分"
    else:
        rec["verdict"] = "PROXY_ONLY"
        rec["why"] = "无自报日增长率可比对，只能用累计净值代理总收益"
    checks.append(rec)

out["funds"] = checks
agg = {}
for x in checks:
    a = agg.setdefault(x["verdict"], {"n": 0, "basis": {}})
    a["n"] += 1
    a["basis"][x["basis"]] = a["basis"].get(x["basis"], 0) + 1
out["verdicts"] = agg

# ---------- §5.4 跨缺口结构 ----------
gap = {}
for r in c.execute("""select fcode, n_obs, return_span_days, dropped_obs, basis_quality, return_basis
                      from fund_metric where period_days=365 and formula_contract=?""", (CONTRACT,)):
    gap.setdefault("dropped_gt0", 0)
    if (r["dropped_obs"] or 0) > 0:
        gap["dropped_gt0"] += 1
    if (r["return_span_days"] or 0) < 360:
        gap["span_lt360"] = gap.get("span_lt360", 0) + 1
    gap.setdefault("quality", {})
    gap["quality"][r["basis_quality"]] = gap["quality"].get(r["basis_quality"], 0) + 1
# 抽样 30 只有 dropped_obs 的基金，量出实际间隔结构
sample = [r["fcode"] for r in c.execute("""select fcode from fund_metric
   where period_days=365 and formula_contract=? and dropped_obs>0 order by dropped_obs desc limit 30""", (CONTRACT,))]
gaps = []
for fc in sample:
    ds = [x[0] for x in c.execute("select nav_date from fund_nav_daily where fcode=? order by nav_date", (fc,))]
    from datetime import date
    dd = [date.fromisoformat(x) for x in ds]
    iv = [(dd[i]-dd[i-1]).days for i in range(1, len(dd)) if dd[i] > dd[i-1]]
    big = [x for x in iv if x > 7]
    gaps.append({"fcode": fc, "n": len(dd), "median_gap": median(iv) if iv else None,
                 "max_gap": max(iv) if iv else None, "gaps_gt7": len(big)})
gap["sample"] = gaps
out["gaps"] = gap

# ---------- §6.3 零回撤分类 ----------
z = []
for r in c.execute("""select m.fcode, m.mdd_dec, m.vol_dec, m.n_obs, m.return_span_days,
        m.basis_quality, m.return_basis, m.dropped_obs, m.calmar_dec
        from fund_metric m where m.period_days=365 and m.formula_contract=? and m.mdd_dec=0""", (CONTRACT,)):
    nr = nav_rows(r["fcode"])
    with_g = sum(1 for x in nr if x["growth_pct"] is not None)
    zero_days = sum(1 for x in nr if x["growth_pct"] == 0)
    z.append({"fcode": r["fcode"], "vol": r["vol_dec"], "n_obs": r["n_obs"],
              "span": r["return_span_days"], "dropped": r["dropped_obs"],
              "basis": r["return_basis"], "quality": r["basis_quality"],
              "calmar": r["calmar_dec"], "nav_rows": len(nr),
              "growth_rows": with_g, "zero_growth_rows": zero_days,
              "flat_share": round(zero_days/with_g, 3) if with_g else None,
              "last_nav": nr[-1]["nav_date"] if nr else None})
def cls(x):
    if (x["span"] or 0) < 300:
        return "short_history"
    if (x["dropped"] or 0) > 0:
        return "gappy_series"
    if x["flat_share"] is not None and x["flat_share"] >= 0.5:
        return "mostly_flat_quotes"
    if (x["vol"] or 0) <= 0.02:
        return "near_zero_vol"
    return "genuine_low_drawdown"
for x in z:
    x["class"] = cls(x)
out["zero_drawdown"] = {"n": len(z), "by_class": {}, "sample": z[:25]}
for x in z:
    out["zero_drawdown"]["by_class"][x["class"]] = out["zero_drawdown"]["by_class"].get(x["class"], 0) + 1

json.dump(out, open("/out/basis_verify.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps({"by_basis": out["by_basis"], "verdicts": out["verdicts"],
                  "gaps": {k: v for k, v in gap.items() if k != "sample"},
                  "zero": out["zero_drawdown"]["by_class"]}, ensure_ascii=False, indent=1))
