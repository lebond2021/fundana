
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
con.execute("PRAGMA query_only=ON")
def q(sql, p=()):
    return [dict(r) for r in con.execute(sql, p).fetchall()]
print("== screen_run 列 ==")
print([r["name"] for r in q("PRAGMA table_info(screen_run)")])
print("\n== daily-2026-12-07-v11 的 runs ==")
for r in q("SELECT run_id, status, created_at, business_date, batch_id, universe_count, base_pass_count, formal_count FROM screen_run WHERE batch_id='daily-2026-12-07-v11' ORDER BY created_at"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== 2026-12-08 当天所有 screen_run ==")
for r in q("SELECT run_id, status, created_at, business_date, batch_id, universe_count, base_pass_count, formal_count FROM screen_run WHERE created_at>='2026-12-08' ORDER BY created_at"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== 2026-11-01 全 NULL 批次明细 ==")
for r in q("SELECT scope, metric, enter_value, exit_value, n FROM screen_threshold WHERE batch_id='2026-11-01' ORDER BY scope, metric"):
    print(json.dumps(r, ensure_ascii=False))
