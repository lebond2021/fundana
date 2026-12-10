import json, sqlite3, sys
conn = sqlite3.connect(sys.argv[1]); conn.row_factory = sqlite3.Row
q = lambda s,*a: [dict(r) for r in conn.execute(s,a).fetchall()]
out = {
 "migrations": q("SELECT version, applied_at FROM schema_migration WHERE version > '0043' ORDER BY version"),
 "cross_1208": q("SELECT batch_id, COUNT(*) n FROM nav_cross_check WHERE business_date='2026-12-08' GROUP BY 1"),
 "snapshot_1208": q("SELECT COUNT(*) n, COUNT(DISTINCT code) c FROM src_snapshot_status WHERE business_date='2026-12-08'")[0],
 "nav_1207": q("SELECT COUNT(*) n FROM fund_nav_daily WHERE nav_date='2026-12-07'")[0],
 "batch": q("SELECT batch_id, kind, status, rows, business_date, nav_as_of, run_id FROM validation_batch ORDER BY started_at"),
}
print(json.dumps(out, ensure_ascii=False, indent=1))