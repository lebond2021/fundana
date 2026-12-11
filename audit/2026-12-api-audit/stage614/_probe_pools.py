import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
rows = c.execute("select context_id, run_id, business_date, nav_as_of, metric_as_of, universe_size, covered_on_as_of, coverage_pct, pools_json, coverage_evidence_json, coverage_as_of, latest_observed_date from run_context_v2 order by created_at desc limit 3").fetchall()
for r in rows:
    p = json.loads(r["pools_json"] or "{}")
    cp = p.get("coverage_policy") or {}
    print(r["context_id"][:8], r["business_date"], r["nav_as_of"], r["metric_as_of"], "univ", r["universe_size"], "cov", r["covered_on_as_of"], r["coverage_pct"], "ev", bool(r["coverage_evidence_json"]), "cov_as_of", r["coverage_as_of"], "latest", r["latest_observed_date"])
    print("  pools keys", list(p.keys())[:12])
    print("  cp", json.dumps({k: cp.get(k) for k in ("pool_size","due_total","due_covered","full_pct","due_pct","status")}, ensure_ascii=False)[:300])
    bc = cp.get("by_class") or {}
    print("  by_class", json.dumps({k: {kk: v.get(kk) for kk in ("due_total","due_covered","pool_size")} for k, v in bc.items()}, ensure_ascii=False)[:400])
