import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, p=()):
    return [dict(r) for r in conn.execute(sql, p)]
out = {}
out["cols_run"] = [r["name"] for r in q("PRAGMA table_info(run)")]
out["recent_runs"] = q("SELECT * FROM run ORDER BY rowid DESC LIMIT 4")
tbls = [r["name"] for r in q("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE '%lock%' OR name LIKE '%lease%')")]
out["lock_tables"] = tbls
for t in tbls:
    out["lock_" + t] = q("SELECT * FROM " + t + " ORDER BY rowid DESC LIMIT 3")
print(json.dumps(out, ensure_ascii=False, default=str))
