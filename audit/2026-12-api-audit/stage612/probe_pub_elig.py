
# -*- coding: utf-8 -*-
"""F-78 取证：gen98/gen99/gen100 三条 publication 的实际发布资格（只读）。"""
import json, sqlite3, datetime
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
out = {"generated_at": datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
       "git_sha": "fcd9d19", "source": "production-readonly", "items": {}}
for g in (98, 99, 100):
    p = c.execute("SELECT * FROM publication WHERE generation=?", (g,)).fetchone()
    sr = c.execute("SELECT * FROM screen_run WHERE run_id=?", (p["run_id"],)).fetchone()
    rc = c.execute("SELECT * FROM run_context_v2 WHERE context_id=?", (p["context_id"],)).fetchone()
    pools = json.loads(rc["pools_json"] or "{}")
    cp = pools.get("coverage_policy") or {}
    sd = pools.get("should_disclose") or {}
    fj = json.loads(sr["freshness_json"] or "{}")
    nav = (fj.get("nav") or {})
    ex = cp.get("exact_date_coverage") or {}
    lg = cp.get("legacy_coverage_90") or {}
    bc = cp.get("by_class") or {}
    due_sum = sum(int((v or {}).get("due_covered") or 0) for v in bc.values())
    due_den = cp.get("due_universe_size")
    item = {
        "generation": g, "publication_id": p["publication_id"], "status": p["status"],
        "run_id": p["run_id"], "context_id": p["context_id"],
        "business_date": rc["business_date"], "screen_run_business_date": sr["business_date"],
        "coverage_policy_business_date": cp.get("business_date"),
        "nav_as_of": p["nav_as_of"], "metric_as_of": p["metric_as_of"],
        "run_context_nav_as_of": rc["nav_as_of"], "run_context_metric_as_of": rc["metric_as_of"],
        "coverage_full": {"num": ex.get("num"), "den": ex.get("den"), "pct": ex.get("pct")},
        "coverage_due": {"num": cp.get("verified_due_covered"), "num_by_class": due_sum,
                         "den": due_den,
                         "pct": round(100.0 * (cp.get("verified_due_covered") or 0) / (due_den or 1), 2),
                         "pct_by_class": round(100.0 * due_sum / (due_den or 1), 2)},
        "thresholds": {"due": cp.get("due_threshold"), "full": cp.get("full_threshold"),
                       "legacy_90": lg.get("threshold_pct"),
                       "due_pass": cp.get("due_pass"), "full_pass": cp.get("full_pass"),
                       "legacy_90_pass": lg.get("pass"), "qualified": cp.get("qualified")},
        "candidates": cp.get("candidate_preview"), "candidate_count": cp.get("candidates"),
        "not_before": cp.get("not_before") or pools.get("not_before"),
        "blocked_by": cp.get("blocked_by"),
        "should_disclose": {"publish_qualified": sd.get("publish_qualified"),
                            "publish_blocker": sd.get("publish_blocker"),
                            "publish_coverage_pct": sd.get("publish_coverage_pct"),
                            "effective_basis": sd.get("effective_basis"),
                            "effective_date": sd.get("effective_date"),
                            "effective_coverage_pct": sd.get("effective_coverage_pct"),
                            "effective_coverage_pct_eligible": sd.get("effective_coverage_pct_eligible"),
                            "size": sd.get("size"),
                            "by_date_denominator": sd.get("by_date_denominator"),
                            "by_date_recent": (sd.get("by_date") or [])[:6]},
        "freshness_nav": {"effective_date": nav.get("effective_date"),
                          "effective_coverage_pct": nav.get("effective_coverage_pct"),
                          "max_date": nav.get("max_date"),
                          "max_coverage_pct": nav.get("max_coverage_pct"),
                          "as_of": nav.get("as_of"), "as_of_frozen": nav.get("as_of_frozen"),
                          "warnings": nav.get("warnings")},
        "freshness_business_date": fj.get("business_date"),
        "params": {k: cp.get("params", {}).get(k) for k in ("covered_on_date", "due_basis_mix")},
        "policy_version": cp.get("policy_version"), "mode": cp.get("mode"),
        "by_class": {k: {kk: vv for kk, vv in (v or {}).items()
                         if kk in ("n", "due", "due_covered", "nav_on_date", "not_due",
                                   "no_series", "unknown_or_unverified")} for k, v in bc.items()},
    }
    ev = nav.get("effective_date")
    item["checks"] = {
        "nav_as_of": p["nav_as_of"], "evidence_effective_date": ev,
        "nav_as_of_equals_evidence_date": p["nav_as_of"] == ev,
        "stale_evidence": p["nav_as_of"] != ev,
        "publish_date_after_evidence": (p["nav_as_of"] or "") > (ev or ""),
        "pass_88_full": bool((ex.get("pct") or 0) >= 88.0),
        "pass_97_due": bool((cp.get("verified_due_covered") or 0) / (due_den or 1) >= 0.97),
        "pass_90_legacy": bool((ex.get("pct") or 0) >= 90.0),
    }
    out["items"][str(g)] = item
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
