
import sqlite3, json, sys
c = sqlite3.connect("file:%s?mode=ro" % sys.argv[1], uri=True)
c.row_factory = sqlite3.Row
def one(s, *a):
    try:
        r = c.execute(s, a).fetchone()
        return r[0] if r else None
    except Exception as e:
        return "ERR:%s" % e
def q(s, *a):
    try:
        return [dict(r) for r in c.execute(s, a)]
    except Exception as e:
        return {"ERR": str(e)}
cols = [r[1] for r in c.execute("PRAGMA table_info(nav_gap_queue)")]
out = {
 "metric_snapshot_rows": one("SELECT COUNT(*) FROM fund_metric_snapshot"),
 "metric_daily_rows": one("SELECT COUNT(*) FROM fund_metric_daily"),
 "metric_daily_latest": one("SELECT MAX(as_of) FROM fund_metric_daily"),
 "publication_context": q("SELECT generation, publication_id, context_id FROM publication ORDER BY generation DESC LIMIT 4"),
 "gap_cols": cols,
 "gap_by_reason": q("SELECT reason, COUNT(*) n FROM nav_gap_queue GROUP BY reason"),
 "raw_origin": q("SELECT origin, COUNT(*) n FROM raw_object GROUP BY origin"),
 "recovery_rows": one("SELECT COUNT(*) FROM publication_recovery"),
 "screen_batch_freeze": q("SELECT batch_id, freeze_status, freeze_detail_json FROM screen_batch ORDER BY rowid DESC LIMIT 2"),
}
print("P_JSON " + json.dumps(out, ensure_ascii=False, default=str))
