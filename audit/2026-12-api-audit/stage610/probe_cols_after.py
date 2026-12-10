import sqlite3
c=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True)
for t in ("fund_metric","fund_metric_daily","screen_decision"):
    cols=[r[1] for r in c.execute(f"pragma table_info({t})")]
    print(t, [x for x in cols if x in ("mdd_observed_only","max_gap_days","obs_freq_days","risk_estimable","risk_estimable_reason","start_date","end_date","confidence_scope","confidence_available","confidence_unavailable_reason","data_quality_score")])
print("schema_version", c.execute("select value from meta where key='schema_version'").fetchone() if True else None)