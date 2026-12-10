import json, sqlite3, sys
conn = sqlite3.connect(sys.argv[1]); conn.row_factory = sqlite3.Row
q = lambda s,*a: [dict(r) for r in conn.execute(s,a).fetchall()]
out = {
 "date_class_all": q("SELECT COALESCE(date_class,'(null)') dc, COUNT(*) n FROM nav_cross_check GROUP BY 1 ORDER BY 2 DESC"),
 "legacy_by_date": q("SELECT business_date, COUNT(*) n FROM nav_cross_check WHERE date_class='legacy' GROUP BY 1 ORDER BY 2 DESC LIMIT 5"),
 "batch_null_rows": q("SELECT COUNT(*) n FROM nav_cross_check WHERE batch_id IS NULL")[0],
 "tables_new": q("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('run_context_v2','universe_scope_v2','validation_batch','daily_lock','daily_lock_event','raw_evidence_gap','raw_refetch_log','publication_recovery') ORDER BY name"),
}
print(json.dumps(out, ensure_ascii=False, indent=1))