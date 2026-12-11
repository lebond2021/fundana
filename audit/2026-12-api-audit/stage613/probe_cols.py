
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
out = {}
def cols(t):
    return [r[1] for r in conn.execute("PRAGMA table_info(%s)" % t)]
def q(sql, args=()):
    return [dict(r) for r in conn.execute(sql, args)]
def one(sql, args=()):
    r = conn.execute(sql, args).fetchone()
    return (dict(r) if r else None)
out["schema_cols"] = {t: cols(t) for t in ("forward_observation","fund_holding","fund_lifecycle_state","coverage_evidence","screen_run","ranking")}
print(json.dumps(out, ensure_ascii=False)[:6000])
