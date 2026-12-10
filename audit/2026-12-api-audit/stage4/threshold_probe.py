
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
con.execute("PRAGMA query_only=ON")
def q(sql, p=()):
    return [dict(r) for r in con.execute(sql, p).fetchall()]
print("== tables ==")
print([r["name"] for r in q("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('screen_threshold','screen_batch','screen_run','fund_metric','fund_metric_daily')")])
print("== screen_batch count ==", q("SELECT COUNT(*) c FROM screen_batch")[0])
print("== screen_batch rows ==")
for r in q("SELECT batch_id, profile, anchor_business_date, config_hash, formula_contract, screen_contract, frozen_at, status, note, baseline_run_id FROM screen_batch ORDER BY frozen_at"):
    print(json.dumps(r, ensure_ascii=False))
print("== screen_threshold batch summary ==")
for r in q("""
  SELECT batch_id, COUNT(*) rows, COUNT(DISTINCT scope) scopes,
         SUM(CASE WHEN enter_value IS NULL THEN 1 ELSE 0 END) null_enter,
         SUM(CASE WHEN exit_value IS NULL THEN 1 ELSE 0 END) null_exit,
         MIN(n) min_n, MAX(n) max_n
  FROM screen_threshold GROUP BY batch_id ORDER BY batch_id"""):
    print(json.dumps(r, ensure_ascii=False))
