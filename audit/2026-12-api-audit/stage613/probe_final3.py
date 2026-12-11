
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
out = {}
def q(sql, args=()):
    return [dict(r) for r in conn.execute(sql, args)]
def one(sql, args=()):
    r = conn.execute(sql, args).fetchone()
    return (dict(r) if r else None)
out["forward_status"] = q("SELECT status, horizon_days, COUNT(*) n FROM forward_observation GROUP BY status, horizon_days ORDER BY horizon_days, status")
out["forward_total"] = one("SELECT COUNT(*) n, COUNT(DISTINCT fcode) funds FROM forward_observation")
out["lifecycle"] = q("SELECT lifecycle_state, disclosure_state, availability_state, COUNT(*) n FROM fund_lifecycle_state GROUP BY 1,2,3 ORDER BY n DESC")
out["holdings_periods"] = q("SELECT report_period, COUNT(*) n FROM fund_holding_bond GROUP BY report_period ORDER BY report_period DESC LIMIT 5")
out["holdings_q3"] = one("SELECT COUNT(*) rows, COUNT(DISTINCT fcode) funds FROM fund_holding_bond WHERE report_period=(SELECT MAX(report_period) FROM fund_holding_bond)")
out["holdings_nonpos"] = one("SELECT COUNT(*) n FROM fund_holding_bond WHERE report_period=(SELECT MAX(report_period) FROM fund_holding_bond) AND (pct_nav IS NULL OR pct_nav<=0)")
out["holdings_gt100"] = one("SELECT COUNT(*) n, MAX(pct_nav) mx FROM fund_holding_bond WHERE report_period=(SELECT MAX(report_period) FROM fund_holding_bond) AND pct_nav>100")
out["publication"] = q("SELECT generation, publication_id, nav_as_of, metric_as_of, status, created_at FROM publication ORDER BY generation DESC LIMIT 3")
out["assessment"] = q("SELECT basis, verdict, coverage_pct, due_pct, legacy_pct, target_nav_date, nav_as_of, evidence_id, codes_json FROM publication_assessment ORDER BY assessed_at DESC LIMIT 4")
out["run_latest"] = one("SELECT run_id, status, nav_as_of, metric_as_of, coverage_pct, coverage_as_of, coverage_evidence_id, business_date FROM screen_run ORDER BY created_at DESC LIMIT 1")
out["picks"] = q("SELECT board, COUNT(*) n FROM screen_pick WHERE run_id=(SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1) GROUP BY board ORDER BY n DESC")
out["metric_end"] = q("SELECT end_date, COUNT(*) n FROM fund_metric_daily WHERE as_of=(SELECT MAX(as_of) FROM fund_metric_daily) GROUP BY end_date ORDER BY n DESC LIMIT 5")
out["nav_dates"] = q("SELECT nav_date, COUNT(*) n FROM fund_nav_daily WHERE nav_date>='2026-12-07' GROUP BY nav_date ORDER BY nav_date")
out["buyable"] = q("SELECT business_date, buyable_state, COUNT(*) n FROM fund_buyable_daily GROUP BY 1,2 ORDER BY 1 DESC, n DESC LIMIT 8")
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
