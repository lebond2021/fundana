
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana-backup-20261208T1320.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
con.execute("PRAGMA query_only=ON")
def q(sql, p=()):
    return [dict(r) for r in con.execute(sql, p).fetchall()]
print("== 备份库 daily-2026-12-07-v11 阈值 ==")
for r in q("SELECT scope, metric, enter_value, exit_value, n, quantile, created_at FROM screen_threshold WHERE batch_id='daily-2026-12-07-v11' ORDER BY scope, metric"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== 备份库该批 screen_batch ==")
for r in q("SELECT * FROM screen_batch WHERE batch_id='daily-2026-12-07-v11'"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== 备份库 12-08 runs ==")
for r in q("SELECT run_id,status,created_at,business_date,batch_id,universe_count,base_pass_count,formal_count FROM screen_run WHERE created_at>='2026-12-08' ORDER BY created_at"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== 备份库全部有空的批次 ==")
for r in q("""SELECT batch_id, COUNT(*) n_rows, SUM(CASE WHEN enter_value IS NULL THEN 1 ELSE 0 END) enter_null
  FROM screen_threshold GROUP BY batch_id HAVING enter_null>0 ORDER BY batch_id"""):
    print(json.dumps(r, ensure_ascii=False))
