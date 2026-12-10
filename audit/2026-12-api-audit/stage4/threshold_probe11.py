
import sqlite3, json
from fundana.screen import engine as E
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
con.execute("PRAGMA query_only=ON")
def q(sql, p=()):
    return [dict(r) for r in con.execute(sql, p).fetchall()]
print("== Q7 逐批空值统计（live DB） ==")
for r in q("""SELECT batch_id, scope, COUNT(*) n_rows,
                     SUM(CASE WHEN enter_value IS NULL AND exit_value IS NULL THEN 1 ELSE 0 END) both_null,
                     SUM(CASE WHEN enter_value IS NULL THEN 1 ELSE 0 END) enter_null,
                     MAX(n) n_col, MIN(n) n_min
              FROM screen_threshold
              GROUP BY batch_id, scope
              HAVING both_null>0
              ORDER BY batch_id, scope"""):
    print(json.dumps(r, ensure_ascii=False))
print("\n== Q7b load_frozen 实测（只读） ==")
for b in ("2026-11-01", "2026-11-01-v3", "2026-11-01-v4", "2026-11-01b", "daily-2026-12-07-v11"):
    d = E.load_frozen(con, b)
    if d is None:
        print(json.dumps({"batch": b, "load_frozen": None}, ensure_ascii=False))
    else:
        g = d["global"]
        print(json.dumps({"batch": b, "load_frozen": "dict",
                          "global_n": g.get("n"),
                          "global_composite": g.get("composite_min"),
                          "global_null_keys": sorted([k for k in g if k != "n" and not k.endswith("_exit") and g[k] is None]),
                          "by_style": sorted(d["by_style"].keys())}, ensure_ascii=False))
print("\n== Q7c 12-07 批次当前 7 个键（live） ==")
for r in q("SELECT scope, metric, enter_value, exit_value, n FROM screen_threshold WHERE batch_id='daily-2026-12-07-v11' AND scope='global' ORDER BY metric"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== Q7d 每批行数分布 ==")
for r in q("SELECT n_rows, COUNT(*) n_batches FROM (SELECT batch_id, COUNT(*) n_rows FROM screen_threshold GROUP BY batch_id) GROUP BY n_rows"):
    print(json.dumps(r, ensure_ascii=False))
