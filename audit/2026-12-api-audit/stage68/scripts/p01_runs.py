
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, args=()):
    return conn.execute(sql, args).fetchall()

print("== schema_version ==")
for r in q("PRAGMA user_version"): print(dict(r))

print("== latest screen_run ==")
for r in q("SELECT * FROM screen_run ORDER BY created_at DESC LIMIT 6"):
    d = dict(r)
    for k in list(d):
        if isinstance(d[k], str) and len(d[k]) > 200: d[k] = d[k][:200] + "..."
    print(json.dumps(d, ensure_ascii=False, default=str))

print("== tables ==")
print([r[0] for r in q("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")])
