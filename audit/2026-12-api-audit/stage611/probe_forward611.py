
import sqlite3, json, statistics as st
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
cohorts = list(c.execute("SELECT cohort_id, run_id, publication_id, business_date FROM forward_cohort WHERE is_revision=0 ORDER BY business_date"))
obs = {}
for r in c.execute("SELECT cohort_id, fcode, horizon_days, status, total_return_pct, mdd_dec FROM forward_observation WHERE horizon_days=30"):
    obs.setdefault(r["cohort_id"], []).append(dict(r))
boards = {}
for r in c.execute("SELECT run_id, board, fcode FROM screen_pick"):
    boards.setdefault((r["run_id"], r["board"]), set()).add(r["fcode"])
out = {"cohorts": [], "boards": {}, "control": {}}
pooled = {}
for ch in cohorts:
    o = obs.get(ch["cohort_id"]) or []
    mat = [x for x in o if x["status"] == "matured" and x["total_return_pct"] is not None]
    out["cohorts"].append({"cohort_id": ch["cohort_id"], "business_date": ch["business_date"],
                           "obs": len(o), "matured": len(mat)})
    if not mat:
        continue
    rets = [x["total_return_pct"] for x in mat]
    out["control"].setdefault("pool", []).extend(rets)
    byc = {}
    for (run_id, board), members in boards.items():
        if run_id != ch["run_id"]:
            continue
        sel = [x for x in mat if x["fcode"] in members]
        if not sel:
            continue
        pooled.setdefault(board, []).extend([x["total_return_pct"] for x in sel])
        byc[board] = {"n": len(sel),
                      "mean": round(st.mean([x["total_return_pct"] for x in sel]), 4),
                      "neg": round(sum(1 for x in sel if x["total_return_pct"] < 0) / len(sel), 3)}
    out["boards"][ch["business_date"]] = byc
def agg(vals):
    if not vals: return None
    return {"n": len(vals), "mean": round(st.mean(vals), 4), "median": round(st.median(vals), 4),
            "neg": round(sum(1 for v in vals if v < 0) / len(vals), 3),
            "p10": round(sorted(vals)[int(0.1*len(vals))], 4), "p90": round(sorted(vals)[int(0.9*len(vals))-1], 4)}
out["pooled"] = {k: agg(v) for k, v in pooled.items()}
out["pool_all"] = agg(out["control"].get("pool") or [])
mdd = [x["mdd_dec"] for ch in cohorts for x in (obs.get(ch["cohort_id"]) or []) if x["status"]=="matured" and x["mdd_dec"] is not None]
out["pool_mdd"] = {"n": len(mdd), "mean": round(st.mean(mdd), 5) if mdd else None,
                   "worst": round(min(mdd), 5) if mdd else None}
print(json.dumps(out, ensure_ascii=False, indent=1))
