"""Stage 6.14 §4.2 实验 A/B：事件驱动总收益的独立复核与经济差异。

A1：refcalc（独立实现，只用公开公式 + 真实事件）vs fund_metric_daily（当前生产）
A2：refcalc vs totalreturn(event 模式，候选生产实现) —— 两套独立代码必须一致
B ：同一批基金在 daily_growth / event / accum / price 四种口径下的经济差异，
    以及"口径切换会改变哪些资格判定"（return_proxy 标记、年化差 >0.5pp 的只数）。

只读：连接串带 mode=ro，不写任何表。
"""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, "/opt/src")
import fundana
import fundana.config as fcfg
assert fundana.__file__.startswith("/opt/src"), fundana.__file__
fcfg.ROOT = Path("/app")

import sqlite3
from fundana.metrics import refcalc, totalreturn as tr

cfg = fcfg.load_config()
rf = float(cfg.get("risk", "risk_free_rate", default=0.0))
mar = float(cfg.get("risk", "mar", default=0.0))
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row

pub = conn.execute("SELECT publication_id, generation, nav_as_of FROM publication"
                   " ORDER BY generation DESC LIMIT 1").fetchone()
as_of = str(pub["nav_as_of"])
period = 365
start = (date.fromisoformat(as_of) - timedelta(days=period)).isoformat()

# ---- 样本：149 只分层样本 + 47 只 accum_proxy + 事件/冲突/周频/短债/缺口/低波/榜单
codes = []
sample_file = Path("/s/refcalc_sample_codes.txt")
if sample_file.exists():
    codes += [c.strip() for c in sample_file.read_text().split(",") if c.strip()]
extra = {}
for r in conn.execute("SELECT DISTINCT fcode FROM fund_metric_daily WHERE as_of=?"
                      " AND period_days=365 AND return_basis='accum_proxy'", (as_of,)):
    extra.setdefault("accum_proxy", []).append(r[0])
for r in conn.execute("SELECT DISTINCT fcode FROM fund_corporate_action"):
    extra.setdefault("has_event", []).append(r[0])
for r in conn.execute("SELECT DISTINCT fcode FROM fund_metric WHERE period_days=365"
                      " AND obs_freq_days>=4"):
    extra.setdefault("weekly", []).append(r[0])
for r in conn.execute("SELECT DISTINCT fcode FROM screen_run_input WHERE run_id=(SELECT"
                      " run_id FROM screen_run ORDER BY created_at DESC LIMIT 1)"
                      " AND style_code='bond_short'"):
    extra.setdefault("short", []).append(r[0])
for r in conn.execute("SELECT DISTINCT fcode FROM fund_metric WHERE period_days=365"
                      " AND risk_estimable=0"):
    extra.setdefault("gap", []).append(r[0])
for k, v in extra.items():
    codes += v[:40]
codes = list(dict.fromkeys(codes))

FIELDS = ("total_return_pct", "annual_dec", "vol_dec", "mdd_dec", "sharpe", "sortino", "calmar")
CAPS = {"sharpe": 5.0, "sortino": 10.0, "calmar": 20.0}
rows = []
for fc in codes:
    prod = conn.execute(
        "SELECT formula_contract, return_basis, n_obs, total_return_pct, annual_dec,"
        " vol_dec, mdd_dec, sharpe, sortino, calmar_dec FROM fund_metric_daily"
        " WHERE fcode=? AND as_of=? AND period_days=? ORDER BY formula_contract DESC LIMIT 1",
        (fc, as_of, period)).fetchone()
    ref = refcalc.compute(refcalc.build_series(conn, fc, start, as_of), rf=rf, mar=mar)
    modes = {}
    for mode in tr.MODES:
        s = tr.build_returns(conn, fc, as_of=as_of, period_days=period, mode=mode)
        modes[mode] = tr.summarize(s, period_days=period, risk_free_rate=rf, mar=mar)
    item = {"fcode": fc, "prod": dict(prod) if prod else None,
            "ref": {k: ref.get(k) for k in FIELDS + ("ok", "n_obs", "event_days", "span_days")},
            "modes": {m: {k: modes[m].get(k) for k in FIELDS + ("basis", "events_applied",
                                                                "events_orphan", "dropped",
                                                                "span_days")}
                      for m in tr.MODES}}
    # A1/A2 逐字段差（按 CAPS 截断后比，避免"生产触顶"被当成误差）
    def _diff(a, b):
        out = {}
        for f in FIELDS:
            x, y = a.get(f), b.get(f)
            if x is None or y is None:
                out[f] = None
                continue
            cap = CAPS.get(f)
            if cap is not None:
                x = min(float(x), cap)
                y = min(float(y), cap)
            out[f] = round(float(x) - float(y), 10)
        return out
    item["a1_ref_minus_prod"] = _diff(item["ref"], item["prod"] or {})
    item["a2_ref_minus_cand"] = _diff(item["ref"], modes["event"])
    rows.append(item)

def _stats(key):
    st = {}
    for f in FIELDS:
        vals = [abs(r[key][f]) for r in rows if r[key].get(f) is not None]
        if not vals:
            st[f] = {"n": 0}
            continue
        vals.sort()
        st[f] = {"n": len(vals), "max_abs": round(vals[-1], 8),
                 "median_abs": round(vals[len(vals) // 2], 8),
                 "n_gt_0.5pp" if f in ("total_return_pct", "annual_dec") else "n_gt_tol":
                     sum(1 for v in vals if v > (0.5 if f in ("total_return_pct", "annual_dec") else 0.05))}
    return st

# ---- B：口径间经济差异（同一批基金，四种口径）
b = {}
for mode in tr.MODES:
    ann = [r["modes"][mode]["annual_dec"] for r in rows
           if r["modes"][mode].get("annual_dec") is not None]
    mdd = [r["modes"][mode]["mdd_dec"] for r in rows
           if r["modes"][mode].get("mdd_dec") is not None]
    b[mode] = {"n_annual": len(ann),
               "annual_mean_pct": round(sum(ann) / len(ann) * 100, 6) if ann else None,
               "annual_median_pct": round(sorted(ann)[len(ann) // 2] * 100, 6) if ann else None,
               "mdd_mean_pct": round(sum(mdd) / len(mdd) * 100, 6) if mdd else None,
               "basis_total": {}}
    for r in rows:
        for k, v in (r["modes"][mode]["basis"] or {}).items():
            b[mode]["basis_total"][k] = b[mode]["basis_total"].get(k, 0) + v

# 口径切换对年化的影响（event vs daily_growth，逐只）
flips = []
for r in rows:
    e, g = r["modes"]["event"].get("annual_dec"), r["modes"]["daily_growth"].get("annual_dec")
    if e is None or g is None:
        continue
    d = (e - g) * 100
    if abs(d) > 0.5:
        flips.append({"fcode": r["fcode"], "annual_event_pct": round(e * 100, 6),
                      "annual_growth_pct": round(g * 100, 6), "delta_pp": round(d, 6),
                      "basis_event": r["modes"]["event"]["basis"],
                      "prod_basis": (r["prod"] or {}).get("return_basis")})
flips.sort(key=lambda x: -abs(x["delta_pp"]))

# 事件覆盖：样本里有多少基金在区间内真的用到事件
ev = [r for r in rows if (r["modes"]["event"]["events_applied"] or 0) > 0]
out = {"as_of": as_of, "rf": rf, "mar": mar, "period_days": period,
       "publication": {"publication_id": pub["publication_id"], "generation": pub["generation"]},
       "sample": len(rows), "sample_groups": {k: len(v) for k, v in extra.items()},
       "a1_ref_vs_prod": _stats("a1_ref_minus_prod"),
       "a2_ref_vs_candidate": _stats("a2_ref_minus_cand"),
       "b_modes": b,
       "b_annual_flips": {"n": len(flips), "top": flips[:20]},
       "event_usage": {"funds_with_events_applied": len(ev),
                       "events_applied_total": sum(r["modes"]["event"]["events_applied"] or 0
                                                   for r in rows),
                       "orphans_total": sum(r["modes"]["event"]["events_orphan"] or 0
                                            for r in rows)},
       "rows": rows}
Path("/out/exp_ab_result.json").write_text(json.dumps(out, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
print(json.dumps({k: out[k] for k in ("sample", "sample_groups", "a1_ref_vs_prod",
                                      "a2_ref_vs_candidate", "event_usage")},
                 ensure_ascii=False, indent=1)[:4000])
print("b_modes:", json.dumps(b, ensure_ascii=False)[:1500])
print("flips n:", len(flips), "top:", json.dumps(flips[:5], ensure_ascii=False)[:800])
