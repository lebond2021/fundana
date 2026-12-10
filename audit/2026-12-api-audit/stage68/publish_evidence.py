import json
import sqlite3
import sys

DB = sys.argv[1] if len(sys.argv) > 1 else "/app/var/db/fundana.db"
c = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
c.row_factory = sqlite3.Row
out = {}
run = c.execute("SELECT * FROM run WHERE mode='daily' ORDER BY started_at DESC LIMIT 1").fetchone()
out["run"] = dict(run)
ctx = c.execute("SELECT * FROM run_context_v2 WHERE run_id=? ORDER BY created_at DESC LIMIT 1",
                (run["run_id"],)).fetchone()
pools = json.loads(ctx["pools_json"] or "{}")
out["context"] = {k: ctx[k] for k in ("context_id", "business_date", "nav_as_of",
                                     "metric_as_of", "universe_size", "covered_on_as_of",
                                     "coverage_pct", "screening_size", "monitor_size",
                                     "unknown_lifecycle", "new_fund_backfill_pct")}
pol = pools.get("coverage_policy") or {}
out["policy"] = {k: pol.get(k) for k in ("qualified", "blocked_by", "target_date",
                                        "legacy_coverage_90", "due_pass", "full_pass",
                                        "due_threshold", "full_threshold",
                                        "expected_disclosure_coverage",
                                        "exact_date_coverage",
                                        "unknown_or_unverified_due",
                                        "overdue_disclosure_rate")}
out["evidence_block"] = (pools.get("date_evidence") or {})
pub = c.execute("SELECT * FROM publication ORDER BY generation DESC LIMIT 1").fetchone()
out["publication"] = dict(pub)
scr = c.execute("SELECT run_id, nav_as_of, metric_as_of, base_pass_count, formal_count,"
                " locked_count, universe_count, l9_pass_count, published_count, status,"
                " batch_id, context_id, screen_contract, formula_contract"
                " FROM screen_run ORDER BY business_date DESC LIMIT 1").fetchone()
out["screen_run"] = dict(scr)
boards = c.execute("SELECT board, COUNT(*) n FROM screen_pick WHERE run_id=?"
                   " GROUP BY board ORDER BY board", (scr["run_id"],)).fetchall()
out["boards"] = {r["board"]: r["n"] for r in boards}
out["threshold_meta"] = [dict(r) for r in c.execute(
    "SELECT batch_id, scope, key, value_json FROM screen_threshold_meta"
    " WHERE batch_id=(SELECT batch_id FROM screen_run WHERE run_id=?)"
    " ORDER BY scope, key", (scr["run_id"],))]
out["attempt"] = dict(c.execute("SELECT * FROM publication_attempt ORDER BY attempt_id DESC LIMIT 1").fetchone())
out["metric_rows_as_of"] = c.execute("SELECT COUNT(*) FROM fund_metric WHERE end_date=?",
                                     (scr["nav_as_of"],)).fetchone()[0]
out["metric_contracts"] = [dict(r) for r in c.execute(
    "SELECT formula_contract, COUNT(*) n FROM fund_metric WHERE end_date=? GROUP BY 1",
    (scr["nav_as_of"],))]
print(json.dumps(out, ensure_ascii=False, indent=1)[:12000])
