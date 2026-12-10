
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
con.execute("PRAGMA query_only=ON")
def q(sql, p=()):
    return [dict(r) for r in con.execute(sql, p).fetchall()]

print("== 全库：存在空 enter 的批次 ==")
for r in q("""SELECT batch_id, COUNT(*) n_rows,
   SUM(CASE WHEN enter_value IS NULL THEN 1 ELSE 0 END) enter_null,
   SUM(CASE WHEN enter_value IS NULL AND exit_value IS NULL THEN 1 ELSE 0 END) both_null
   FROM screen_threshold GROUP BY batch_id HAVING enter_null>0 ORDER BY batch_id"""):
    print(json.dumps(r, ensure_ascii=False))
print("(空 = 当前生产库没有全 NULL/部分 NULL 批次)")

print("\n== daily-2026-12-07-v11 明细 ==")
for r in q("""SELECT scope, metric, enter_value, exit_value, n, quantile, created_at
   FROM screen_threshold WHERE batch_id='daily-2026-12-07-v11' ORDER BY scope, metric"""):
    print(json.dumps(r, ensure_ascii=False))
print("\n== 该批次 screen_batch ==")
for r in q("SELECT * FROM screen_batch WHERE batch_id='daily-2026-12-07-v11'"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== 该批次 screen_run ==")
for r in q("""SELECT run_id, status, created_at, business_date, batch_id, base_pass_count, universe_count, formal_count, notes
   FROM screen_run WHERE batch_id='daily-2026-12-07-v11' ORDER BY created_at"""):
    print(json.dumps(r, ensure_ascii=False))
print("\n== screen_run 列名 ==", [r["name"] for r in q("PRAGMA table_info(screen_run)")])
