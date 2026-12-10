
import sqlite3, json, sys
db = sys.argv[1]
c = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
c.row_factory = sqlite3.Row
def q(sql, *a):
    try:
        return [dict(r) for r in c.execute(sql, a).fetchall()]
    except Exception as exc:
        return {"ERR": str(exc)}
def one(sql, *a):
    try:
        r = c.execute(sql, a).fetchone()
        return r[0] if r else None
    except Exception as exc:
        return "ERR:%s" % exc
out = {}
out["schema"] = one("SELECT version FROM schema_migration ORDER BY version DESC LIMIT 1")
out["runs_recent"] = q("SELECT run_id, mode, status, started_at, finished_at, notes FROM run ORDER BY started_at DESC LIMIT 4")
out["publications_recent"] = q("SELECT publication_id, run_id, generation, created_at, nav_as_of, metric_as_of, status, context_id FROM publication ORDER BY generation DESC LIMIT 3")
out["attempts"] = q("SELECT * FROM publication_attempt ORDER BY rowid DESC LIMIT 4")
out["contexts"] = q("SELECT * FROM run_context_v2 ORDER BY business_date DESC LIMIT 3")
out["screen_runs"] = q("SELECT * FROM screen_run ORDER BY rowid DESC LIMIT 2")
out["batches"] = q("SELECT * FROM validation_batch ORDER BY rowid DESC LIMIT 3")
out["locks"] = q("SELECT * FROM daily_lock")
out["gap_stats"] = {
  "queue": one("SELECT COUNT(*) FROM nav_gap_queue"),
  "gave_up": one("SELECT COUNT(*) FROM nav_gap_queue WHERE gave_up_at IS NOT NULL"),
  "by_reason": q("SELECT reason, COUNT(*) n FROM nav_gap_queue GROUP BY reason"),
}
out["nav_dates"] = q("SELECT nav_date, COUNT(*) n FROM fund_nav_daily WHERE nav_date >= '2026-12-01' GROUP BY nav_date ORDER BY nav_date")
out["cross_by_batch"] = q("SELECT batch_id, business_date, COUNT(*) n, SUM(CASE WHEN status='pass' THEN 1 ELSE 0 END) p, SUM(CASE WHEN status='mismatch' THEN 1 ELSE 0 END) m, SUM(CASE WHEN date_class IS NOT NULL THEN 1 ELSE 0 END) dc FROM nav_cross_check WHERE business_date >= '2026-12-07' GROUP BY batch_id, business_date")
out["metric_daily"] = q("SELECT as_of, COUNT(*) n FROM fund_metric_daily GROUP BY as_of ORDER BY as_of DESC LIMIT 3")
out["thresholds"] = q("SELECT batch_id, COUNT(*) n FROM screen_threshold GROUP BY batch_id ORDER BY batch_id DESC LIMIT 4")
out["screen_batch"] = q("SELECT * FROM screen_batch ORDER BY rowid DESC LIMIT 2")
out["raw_origin"] = q("SELECT origin, COUNT(*) n FROM raw_object GROUP BY origin")
print("G6_JSON " + json.dumps(out, ensure_ascii=False, default=str))
