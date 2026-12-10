
import sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
print("== composite_min rows with 50<enter<60 ==")
for r in q("SELECT batch_id,scope,enter_value,n,created_at FROM screen_threshold WHERE metric='composite_min' AND enter_value BETWEEN 50 AND 60 ORDER BY created_at DESC LIMIT 20"):
    print(dict(r))
print("== near 55.3053 (±0.05) ==")
for r in q("SELECT batch_id,scope,metric,enter_value,n,created_at FROM screen_threshold WHERE ABS(enter_value-55.3053)<0.05"):
    print(dict(r))
print("== any annual_min row with 55-ish? no. Check fee? ==")
print("== earliest composite rows ==")
for r in q("SELECT batch_id,scope,enter_value,n,created_at FROM screen_threshold WHERE metric='composite_min' ORDER BY created_at ASC LIMIT 6"):
    print(dict(r))
