import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
out = {
 "gap_gt15_estimable": c.execute("select count(*) from fund_metric where period_days=365 and max_gap_days>15 and risk_estimable=1").fetchone()[0],
 "flagged": c.execute("select count(*) from fund_metric where period_days=365 and max_gap_days>15 and mdd_observed_only=1").fetchone()[0],
 "sample": [dict(r) for r in c.execute("select fcode,max_gap_days,risk_estimable,mdd_observed_only,risk_estimable_reason from fund_metric where period_days=365 and max_gap_days>15 limit 5").fetchall()],
}
print(json.dumps(out, ensure_ascii=False, indent=1))