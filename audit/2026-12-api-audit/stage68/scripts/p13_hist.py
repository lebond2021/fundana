
import sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
print("distinct metric:", [r[0] for r in q("SELECT DISTINCT metric FROM screen_threshold")])
print("rows total:", q("SELECT COUNT(*) c FROM screen_threshold")[0][0])
print("distinct batch:", [r[0] for r in q("SELECT DISTINCT batch_id FROM screen_threshold ORDER BY 1 DESC LIMIT 10")])
print("== composite rows latest ==")
for r in q("SELECT batch_id,scope,metric,enter_value,exit_value,n,quantile,created_at FROM screen_threshold WHERE metric LIKE '%composite%' ORDER BY created_at DESC LIMIT 14"):
    print(r["batch_id"], r["scope"], r["metric"], r["enter_value"], r["exit_value"], r["n"], r["quantile"])
print("== rows whose enter is not 62 among composite ==")
for r in q("SELECT batch_id,scope,enter_value,created_at FROM screen_threshold WHERE metric LIKE '%composite%' AND ABS(enter_value-62.0)>0.05"):
    print(dict(r))
