"""Stage 6.9 只读盘点：run 级表留存、榜单快照、fund 表字段、研究设施现状。"""
import json
import sqlite3

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row

def q(sql, *a):
    return [dict(r) for r in conn.execute(sql, a)]

out = {}
out["tables"] = q("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
names = [t["name"] for t in out["tables"]]
out["rowcounts"] = {}
for t in names:
    try:
        out["rowcounts"][t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    except Exception as e:
        out["rowcounts"][t] = f"ERR {e}"

out["screen_decision_by_run"] = q(
    "SELECT run_id, COUNT(*) n, SUM(passed) passed FROM screen_decision GROUP BY run_id"
    " ORDER BY n DESC LIMIT 12")
out["screen_pick_by_run"] = q(
    "SELECT run_id, COUNT(*) n FROM screen_pick GROUP BY run_id ORDER BY n DESC LIMIT 12")
out["screen_pick_by_run_board"] = q(
    "SELECT run_id, board, COUNT(*) n FROM screen_pick GROUP BY run_id, board"
    " ORDER BY run_id DESC, board LIMIT 60")
out["publications"] = q(
    "SELECT generation, publication_id, run_id, nav_as_of, metric_as_of, status, created_at"
    " FROM publication ORDER BY generation DESC LIMIT 6")
out["fund_cols"] = [r["name"] for r in conn.execute("PRAGMA table_info(fund)")]
out["fund_metric_daily_cols"] = [r["name"] for r in conn.execute("PRAGMA table_info(fund_metric_daily)")]
out["screen_decision_cols"] = [r["name"] for r in conn.execute("PRAGMA table_info(screen_decision)")]
out["screen_pick_cols"] = [r["name"] for r in conn.execute("PRAGMA table_info(screen_pick)")]
# 研究设施
for t in ("forward_cohort", "forward_return", "research_run", "walkforward_fold",
          "dsr_result", "shadow_forward", "publication_rank", "tracker_snapshot"):
    if t in names:
        out.setdefault("research_tables", {})[t] = out["rowcounts"][t]
print(json.dumps(out, ensure_ascii=False, indent=1))
