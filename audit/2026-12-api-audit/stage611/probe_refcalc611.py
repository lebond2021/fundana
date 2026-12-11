
import json, random, sqlite3, sys
sys.path.insert(0, "/app")
from fundana.metrics import refcalc
from fundana.config import load_config
cfg = load_config()
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); conn.row_factory = sqlite3.Row
rf = float(cfg.get("risk","risk_free_rate",default=0.0)); mar = float(cfg.get("risk","mar",default=0.0))
as_of = "2026-12-10"
# 分层样本：短债 / 周频 / 有缺口 / 极低波动 / 榜单
run = conn.execute("SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()[0]
rows = list(conn.execute("""SELECT d.fcode, s.style_code, m.obs_freq_days, m.risk_estimable,
    d.vol_dec, d.mdd_dec
  FROM fund_metric_daily d
  LEFT JOIN fund_metric m ON m.fcode=d.fcode AND m.period_days=365
   AND m.formula_contract=d.formula_contract
  LEFT JOIN screen_run_input s ON s.fcode=d.fcode AND s.run_id=?
  WHERE d.as_of=? AND d.period_days=365""",(run, as_of)))
rng = random.Random(20261211)
by = {"short":[], "weekly":[], "gap":[], "lowvol":[], "boards":[]}
ops = {r[0] for r in conn.execute("SELECT DISTINCT fcode FROM screen_pick WHERE run_id=(SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1)")}
for r in rows:
    fc = r["fcode"]
    if r["style_code"] == "bond_short": by["short"].append(fc)
    if r["obs_freq_days"] and r["obs_freq_days"] >= 4: by["weekly"].append(fc)
    if r["risk_estimable"] == 0: by["gap"].append(fc)
    if r["vol_dec"] is not None and r["vol_dec"] < 0.005: by["lowvol"].append(fc)
    if fc in ops: by["boards"].append(fc)
sample = []
for k, v in by.items():
    rng.shuffle(v)
    sample += v[:30]
sample = list(dict.fromkeys(sample))
print(json.dumps({k: len(v) for k, v in by.items()}), file=sys.stderr)
out = {"as_of": as_of, "rf": rf, "mar": mar, "pools": {k: len(v) for k, v in by.items()},
       "sample": len(sample), "rows": [], "summary": {}}
for fc in sample:
    out["rows"].append(refcalc.compare_with_metric(conn, fc, as_of=as_of, period_days=365, rf=rf, mar=mar))
fields = ("total_return_pct","annual_dec","vol_dec","mdd_dec","sharpe","sortino","calmar")
stats = {f: {"n":0,"max_abs":0.0,"median_abs":0.0,"n_gt_tol":0,"vals":[]} for f in fields}
tol = {"total_return_pct":0.5,"annual_dec":0.5,"vol_dec":0.005,"mdd_dec":0.005,"sharpe":0.05,"sortino":0.05,"calmar":0.05}
st = {}
for r in out["rows"]:
    st[r["status"]] = st.get(r["status"],0)+1
    for f in fields:
        d = (r.get("diff") or {}).get(f)
        if d is None: continue
        s = stats[f]; s["n"] += 1; s["vals"].append(abs(d)); s["max_abs"] = max(s["max_abs"], abs(d))
        if abs(d) > tol[f]: s["n_gt_tol"] += 1
for f, s in stats.items():
    v = sorted(s.pop("vals")); s["median_abs"] = round(v[len(v)//2], 6) if v else None
    s["max_abs"] = round(s["max_abs"], 6); s["tolerance"] = tol[f]
out["summary"] = {"status": st, "fields": stats}
best = sorted([r for r in out["rows"] if r.get("diff")], key=lambda r: -(abs(r["diff"].get("total_return_pct") or 0)))[:8]
out["worst_total_return"] = [{"fcode": r["fcode"], "diff": r["diff"]["total_return_pct"],
    "ref": r["ref"].get("total_return_pct"), "prod": r["prod"].get("total_return_pct"),
    "ref_basis_events": r["ref"].get("event_days"), "prod_contract": r["prod"].get("formula_contract"),
    "n_obs_ref": r["ref"].get("n_obs"), "n_obs_prod": r["prod"].get("n_obs")} for r in best]
print(json.dumps(out, ensure_ascii=False))
