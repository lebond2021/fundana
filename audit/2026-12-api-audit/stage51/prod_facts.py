
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
def q(sql, *a):
    return [dict(r) for r in c.execute(sql, a).fetchall()]
out = {}
tabs = [r["name"] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
out["has_schema_migrations"] = [t for t in tabs if "migrat" in t or "schema" in t]
for t in out["has_schema_migrations"]:
    out[t] = q("SELECT * FROM %s ORDER BY 1 DESC LIMIT 3" % t)
out["publication_latest"] = q("SELECT generation, publication_id, run_id, nav_as_of, metric_as_of, status, created_at FROM publication ORDER BY generation DESC LIMIT 3")
out["run_running"] = q("SELECT run_id, mode, status, started_at, heartbeat_at FROM run WHERE status IN ('running','started') ORDER BY started_at DESC LIMIT 5")
out["run_latest"] = q("SELECT run_id, mode, status, started_at, finished_at, notes FROM run ORDER BY started_at DESC LIMIT 4")
out["locks"] = q("SELECT * FROM daily_lock") if "daily_lock" in tabs else "no table"
out["snap_1208"] = q("SELECT COUNT(*) n, COUNT(DISTINCT raw_sha256) shas FROM src_snapshot_status WHERE business_date='2026-12-08'")
out["nav_max"] = q("SELECT MAX(nav_date) d, COUNT(*) n FROM fund_nav_daily WHERE nav_date>='2026-12-01'")
out["raw_objects"] = q("SELECT COUNT(*) n, SUM(bytes_gz) b FROM raw_object")
out["att_cols"] = [r[1] for r in c.execute("PRAGMA table_info(publication_attempt)")]
out["att"] = q("SELECT * FROM publication_attempt ORDER BY rowid DESC LIMIT 3")
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))
