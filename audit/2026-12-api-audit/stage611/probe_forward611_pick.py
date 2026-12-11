"""P0-5：已成熟 30 天真实前瞻研究（成员取 screen_pick 冻结记录，真实后续净值）。"""
import json, random, sqlite3, sys
sys.stdout.reconfigure(encoding="utf-8")
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
BOARDS = ["bond_stable", "bond_enhanced", "bond_core", "bond_core10", "bond_long"]
cohorts = list(c.execute("""SELECT c.cohort_id, c.business_date, c.run_id
  FROM forward_cohort c WHERE EXISTS (SELECT 1 FROM forward_observation o
   WHERE o.cohort_id=c.cohort_id AND o.status='matured') ORDER BY c.business_date"""))
res = {"cohorts": [], "boards": {}, "guards": {}}
for ch in cohorts:
    obs = {r["fcode"]: r for r in c.execute(
        "SELECT fcode,total_return_pct,mdd_dec,n_obs,start_date,end_date FROM forward_observation"
        " WHERE cohort_id=? AND horizon_days=30 AND status='matured'", (ch["cohort_id"],))}
    picks = {}
    for r in c.execute("SELECT board, fcode, rank FROM screen_pick WHERE run_id=?", (ch["run_id"],)):
        picks.setdefault(r["board"], set()).add(r["fcode"])
    entry = {"cohort_id": ch["cohort_id"], "business_date": ch["business_date"],
             "run_id": ch["run_id"], "matured": len(obs), "boards": {}}
    used = set()
    for b in BOARDS:
        mem = picks.get(b, set())
        if not mem:
            entry["boards"][b] = {"members": 0}
            continue
        used |= mem
        vals = [obs[fc] for fc in mem if fc in obs and obs[fc]["total_return_pct"] is not None]
        rets = [v["total_return_pct"] for v in vals]
        mdds = [v["mdd_dec"] for v in vals if v["mdd_dec"] is not None]
        st = {"members": len(mem), "observed": len(vals)}
        if rets:
            st.update(mean_ret=round(sum(rets)/len(rets),4),
                      median_ret=round(sorted(rets)[len(rets)//2],4),
                      neg_ratio=round(sum(1 for x in rets if x<0)/len(rets),4),
                      mean_mdd=round(sum(mdds)/len(mdds),4) if mdds else None)
        entry["boards"][b] = st
    ctrl = [v for fc, v in obs.items() if fc not in used and v["total_return_pct"] is not None]
    crets = sorted(v["total_return_pct"] for v in ctrl)
    entry["control"] = {"n": len(crets),
                        "mean_ret": round(sum(crets)/len(crets),4) if crets else None,
                        "median_ret": round(crets[len(crets)//2],4) if crets else None,
                        "neg_ratio": round(sum(1 for x in crets if x<0)/len(crets),4) if crets else None}
    rng = random.Random(20261211)
    for b, st in entry["boards"].items():
        k = st.get("observed") or 0
        if not k or not crets: continue
        draws = sorted(sum(rng.sample(crets, min(k, len(crets))))/min(k,len(crets)) for _ in range(200))
        st["random_p5"] = round(draws[10],4); st["random_p50"] = round(draws[99],4)
        st["random_p95"] = round(draws[189],4)
        st["excess_vs_control"] = (round(st["mean_ret"] - entry["control"]["mean_ret"],4)
                                   if st.get("mean_ret") is not None and entry["control"]["mean_ret"] is not None else None)
        st["beats_median_random"] = st.get("mean_ret") is not None and st["mean_ret"] > st["random_p50"]
    res["cohorts"].append(entry)
    for b, st in entry["boards"].items():
        agg = res["boards"].setdefault(b, {"cohorts":0,"obs":0,"rets":[],"ctrl":[],"mdds":[]})
        if st.get("observed"):
            agg["cohorts"] += 1; agg["obs"] += st["observed"]; agg["rets"].append(st["mean_ret"])
            if st.get("mean_mdd") is not None: agg["mdds"].append(st["mean_mdd"])
            if entry["control"]["mean_ret"] is not None: agg["ctrl"].append(entry["control"]["mean_ret"])
summary = {}
for b, agg in res["boards"].items():
    rets, ctrl, mdds = agg["rets"], agg["ctrl"], agg["mdds"]
    pairs = [r-x for r,x in zip(rets,ctrl)] if len(rets)==len(ctrl) else []
    summary[b] = {"cohorts": agg["cohorts"], "obs": agg["obs"],
                  "mean_ret": round(sum(rets)/len(rets),4) if rets else None,
                  "mean_control": round(sum(ctrl)/len(ctrl),4) if ctrl else None,
                  "mean_excess": round(sum(pairs)/len(pairs),4) if pairs else None,
                  "pos_cohorts": sum(1 for x in pairs if x>0) if pairs else None,
                  "mean_mdd": round(sum(mdds)/len(mdds),4) if mdds else None}
res["summary"] = summary
# 90/180 状态
res["horizon_status"] = [dict(r) for r in c.execute(
    "SELECT horizon_days, status, COUNT(*) n FROM forward_observation GROUP BY 1,2")]
print(json.dumps(res, ensure_ascii=False))
