
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
con.execute("PRAGMA query_only=ON")
def q(sql, p=()):
    return [dict(r) for r in con.execute(sql, p).fetchall()]
for r in q("SELECT run_id, created_at, nav_as_of, metric_as_of, freshness_json, board_trim_json FROM screen_run WHERE run_id IN ('20261208T073224-screen-75f289','20261208T132728-screen-4553f3') ORDER BY created_at"):
    fj = json.loads(r["freshness_json"]) if r["freshness_json"] else None
    print(json.dumps({"run_id": r["run_id"], "created_at": r["created_at"], "nav_as_of": r["nav_as_of"],
                      "metric_as_of": r["metric_as_of"],
                      "warnings": (fj or {}).get("warnings"),
                      "metric": {k: (fj or {}).get("metric", {}).get(k) for k in ("metric_as_of","metric_max_date","lookahead_rows","missing","covered")},
                      "trim": r["board_trim_json"][:300] if r["board_trim_json"] else None},
                     ensure_ascii=False, indent=1))
print("\n== 07:32 run 的 base_pass 与 L 层分布（board_trim_json 全文键） ==")
r = q("SELECT board_trim_json FROM screen_run WHERE run_id='20261208T073224-screen-75f289'")[0]
print((r["board_trim_json"] or "")[:1500])
