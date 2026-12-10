
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
con.execute("PRAGMA query_only=ON")
def q(sql, p=()):
    return [dict(r) for r in con.execute(sql, p).fetchall()]
print("== screen_threshold 总量 ==", q("SELECT COUNT(*) rows, COUNT(DISTINCT batch_id) batches FROM screen_threshold")[0])
print("\n== 每批阈值行数与空值数（只列有空的或行数异常） ==")
rows = q("""
  SELECT batch_id, COUNT(*) n_rows, COUNT(DISTINCT scope) n_scopes,
         SUM(CASE WHEN enter_value IS NULL AND exit_value IS NULL THEN 1 ELSE 0 END) both_null,
         SUM(CASE WHEN enter_value IS NULL THEN 1 ELSE 0 END) enter_null,
         MIN(n) min_n, MAX(n) max_n,
         MIN(created_at) first_at, MAX(created_at) last_at
  FROM screen_threshold GROUP BY batch_id ORDER BY batch_id""")
for r in rows:
    print(json.dumps(r, ensure_ascii=False))
print("\n== 批次数 ==", len(rows))
print("\n== 近 10 批 ==")
for r in rows[-10:]:
    print(json.dumps(r, ensure_ascii=False))
