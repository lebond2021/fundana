"""§九 回滚演练：1.0.1 在 0050 库上强制日更后的写入影响。"""
import json
import sqlite3
import sys

DB = sys.argv[1]
conn = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
conn.row_factory = sqlite3.Row


def q(sql, *a):
    return [dict(r) for r in conn.execute(sql, a).fetchall()]


out = {}
out["schema"] = q("SELECT version FROM schema_migration ORDER BY version DESC LIMIT 1")
out["publication_top"] = q(
    "SELECT publication_id, run_id, generation, nav_as_of, metric_as_of, status,"
    " created_at FROM publication ORDER BY generation DESC LIMIT 3")
try:
    out["publication_context"] = q(
        "SELECT publication_id, generation, context_id FROM publication"
        " ORDER BY generation DESC LIMIT 3")
except sqlite3.Error as exc:
    out["publication_context"] = "ERR:%s" % exc
out["screen_run_top"] = q(
    "SELECT run_id, business_date, nav_as_of, metric_as_of, status, universe_count,"
    " base_pass_count, formal_count, COALESCE(context_id,'') AS context_id, batch_id"
    " FROM screen_run ORDER BY rowid DESC LIMIT 3")
out["run_context_v2"] = q(
    "SELECT context_id, run_id, business_date, nav_as_of, universe_size, covered_on_as_of,"
    " coverage_pct, status, source FROM run_context_v2 ORDER BY rowid DESC LIMIT 5")
out["run_context_v2_count"] = q("SELECT COUNT(*) AS n FROM run_context_v2")
out["validation_batch"] = q(
    "SELECT batch_id, kind, status, rows, run_id, nav_as_of, business_date, finished_at"
    " FROM validation_batch ORDER BY rowid DESC LIMIT 5")
out["validation_batch_count"] = q("SELECT COUNT(*) AS n FROM validation_batch")
out["nav_cross_check_batch"] = q(
    "SELECT COUNT(*) AS n, SUM(CASE WHEN batch_id IS NULL THEN 1 ELSE 0 END) AS null_batch"
    " FROM nav_cross_check WHERE business_date='2026-12-08'")
out["attempts"] = q(
    "SELECT attempt_id, run_id, status, generation FROM publication_attempt"
    " ORDER BY attempt_id DESC LIMIT 4")
out["run_top"] = q(
    "SELECT run_id, mode, status, notes, started_at, finished_at FROM run"
    " ORDER BY rowid DESC LIMIT 4")
out["daily_lock"] = q("SELECT lock_name, owner, run_id, fence, released_at FROM daily_lock")
print(json.dumps(out, ensure_ascii=False, indent=1))
