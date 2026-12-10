
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, args=()):
    return conn.execute(sql, args).fetchall()

print("== screen_threshold for daily-2026-12-08-v11 ==")
rows = q("SELECT * FROM screen_threshold WHERE batch_id=? ORDER BY scope, metric", ("daily-2026-12-08-v11",))
print("rows:", len(rows))
by = {}
for r in rows:
    by.setdefault(r["scope"], {})[r["metric"]] = (r["enter_value"], r["exit_value"], r["n"], r["quantile"])
for scope, m in by.items():
    print("--", scope, "n=", m.get("composite_min", (None,None,None))[2])
    for k,v in m.items():
        print("   %-24s enter=%-10s exit=%-10s q=%s" % (k, v[0], v[1], v[3]))
print("scopes:", [ (r["scope"], r["n"]) for r in q("SELECT DISTINCT scope, n FROM screen_threshold WHERE batch_id=?", ("daily-2026-12-08-v11",))])
