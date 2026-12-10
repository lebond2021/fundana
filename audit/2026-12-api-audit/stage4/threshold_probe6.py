
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
con.execute("PRAGMA query_only=ON")
def q(sql, p=()):
    return [dict(r) for r in con.execute(sql, p).fetchall()]
print("== Q6a 每个 anchor_business_date 的批次数 ==")
for r in q("SELECT anchor_business_date, COUNT(*) n_batches, GROUP_CONCAT(batch_id) batches FROM screen_batch GROUP BY anchor_business_date ORDER BY anchor_business_date"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== Q6b 每个 business_date 的 run 数与涉及 batch 数 ==")
for r in q("SELECT business_date, COUNT(*) n_runs, COUNT(DISTINCT batch_id) n_batches, GROUP_CONCAT(DISTINCT batch_id) batches FROM screen_run GROUP BY business_date ORDER BY business_date"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== Q6c 同 batch 多次 run（>1） ==")
for r in q("SELECT batch_id, COUNT(*) n_runs, GROUP_CONCAT(run_id) runs FROM screen_run GROUP BY batch_id HAVING n_runs>1 ORDER BY n_runs DESC"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== Q6d 一个 batch 对应的 business_date 是否唯一 ==")
for r in q("SELECT batch_id, COUNT(DISTINCT business_date) n_bd, GROUP_CONCAT(DISTINCT business_date) bds FROM screen_run GROUP BY batch_id HAVING n_bd>1"):
    print(json.dumps(r, ensure_ascii=False))
