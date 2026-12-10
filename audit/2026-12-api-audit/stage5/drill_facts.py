"""隔离卷事实核对（只读）：drill 卷里的 run / screen_run / publication / 跨源行。

老库（0043）缺表是正常现象，逐项 try 并在结果里写明缺什么，便于迁移前基线对照。
"""
import json
import sqlite3
import sys

db = sys.argv[1] if len(sys.argv) > 1 else "/app/var/db/fundana.db"
conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
conn.row_factory = sqlite3.Row
out = {}


def q(sql, *a):
    return [dict(r) for r in conn.execute(sql, a).fetchall()]


def safe(key, fn):
    try:
        out[key] = fn()
    except Exception as exc:                                  # noqa: BLE001
        out[key] = "ERROR: %s" % exc


safe("schema", lambda: [r["version"] for r in q("SELECT version FROM schema_migration ORDER BY version")])
safe("publication", lambda: q(
    "SELECT publication_id, run_id, generation, status, nav_as_of, metric_as_of, revision_path"
    " FROM publication ORDER BY generation DESC LIMIT 5"))
safe("run_recent", lambda: q(
    "SELECT run_id, mode, started_at, status, notes FROM run"
    " WHERE started_at >= '2026-12-04' ORDER BY started_at DESC LIMIT 12"))
safe("screen_recent", lambda: q(
    "SELECT run_id, business_date, nav_as_of, metric_as_of, status FROM screen_run"
    " WHERE business_date >= '2026-12-03' ORDER BY business_date DESC LIMIT 12"))
safe("run_context", lambda: q(
    "SELECT business_date, run_id, nav_as_of, metric_as_of, universe_size, covered_on_as_of,"
    " coverage_pct FROM run_context ORDER BY business_date DESC LIMIT 5"))
safe("cross_by_date", lambda: q(
    "SELECT business_date, COUNT(*) AS n FROM nav_cross_check"
    " GROUP BY business_date ORDER BY business_date DESC LIMIT 6"))
safe("universe_scope_days", lambda: q(
    "SELECT business_date, COUNT(*) AS n, SUM(included) AS inc FROM universe_scope"
    " GROUP BY business_date ORDER BY business_date DESC LIMIT 5"))
safe("gap_queue", lambda: q("SELECT COUNT(*) AS n FROM nav_gap_queue"))
safe("tables", lambda: [r["name"] for r in q(
    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")])
safe("db_bytes", lambda: q("PRAGMA page_count")[0]["page_count"] * q("PRAGMA page_size")[0]["page_size"])
print(json.dumps(out, ensure_ascii=False, indent=1))
