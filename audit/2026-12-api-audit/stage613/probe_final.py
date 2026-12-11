
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
out = {}
def q(sql, args=()):
    return [dict(r) for r in conn.execute(sql, args)]
def one(sql, args=()):
    r = conn.execute(sql, args).fetchone()
    return (dict(r) if r else None)

# 1) forward observation counters
out["forward_status"] = q("SELECT status, horizon_days, COUNT(*) n FROM forward_observation GROUP BY status, horizon_days ORDER BY horizon_days, status")
out["forward_total"] = one("SELECT COUNT(*) n, COUNT(DISTINCT fund_code) funds FROM forward_observation")

# 2) lifecycle
out["lifecycle"] = q("SELECT lifecycle_status, nav_availability, COUNT(*) n FROM fund_lifecycle_state GROUP BY lifecycle_status, nav_availability ORDER BY n DESC")

# 3) holdings Q3
out["holdings_q3"] = one("SELECT COUNT(*) rows, COUNT(DISTINCT fund_code) funds FROM fund_holding WHERE report_period LIKE '2026Q3%' OR report_period='2026-09-30'")
out["holdings_periods"] = q("SELECT report_period, COUNT(*) n FROM fund_holding GROUP BY report_period ORDER BY report_period DESC LIMIT 6")
out["holdings_nonpos"] = one("SELECT COUNT(*) n FROM fund_holding WHERE report_period='2026-09-30' AND (pct_nav IS NULL OR pct_nav<=0)")
out["holdings_pct_gt100"] = one("SELECT COUNT(*) n FROM fund_holding WHERE report_period='2026-09-30' AND pct_nav>100")

# 4) publication / coverage evidence for gen100
pub = one("SELECT generation, publication_id, nav_as_of, metric_as_of, status, created_at FROM publication ORDER BY generation DESC LIMIT 2")
out["publication"] = pub
out["coverage_evidence"] = q("SELECT * FROM coverage_evidence ORDER BY rowid DESC LIMIT 3")
out["screen_run_latest"] = one("SELECT run_id, nav_as_of, coverage_pct, freshness_json, boards_json IS NOT NULL has_boards, created_at FROM screen_run ORDER BY created_at DESC LIMIT 1")

# 5) ranking boards counts + locked/risk codes for gen100
out["board_counts"] = q("SELECT board, COUNT(*) n FROM ranking WHERE publication_id=(SELECT publication_id FROM publication ORDER BY generation DESC LIMIT 1) GROUP BY board ORDER BY n DESC")

# 6) metric daily end_date distribution
out["metric_end_date"] = q("SELECT end_date, COUNT(*) n FROM fund_metric_daily WHERE as_of=(SELECT MAX(as_of) FROM fund_metric_daily) GROUP BY end_date ORDER BY n DESC LIMIT 6")

# 7) nav latest date and same-day counts
out["nav_latest"] = one("SELECT MAX(nav_date) d, COUNT(*) n FROM fund_nav_daily WHERE nav_date=(SELECT MAX(nav_date) FROM fund_nav_daily)")
out["nav_by_date"] = q("SELECT nav_date, COUNT(*) n FROM fund_nav_daily WHERE nav_date>='2026-12-04' GROUP BY nav_date ORDER BY nav_date")
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
