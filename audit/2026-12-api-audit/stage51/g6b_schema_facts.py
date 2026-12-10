
import sqlite3, json
c = sqlite3.connect("file:/restore/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
out = {}
out["migrations_tail"] = [dict(r) for r in c.execute("SELECT version, applied_at FROM schema_migration ORDER BY version DESC LIMIT 8")]
out["tables"] = c.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
for t in ("publication","fund","fund_nav_daily","screen_run","fund_metric","nav_cross_check","raw_object","run_context","universe_scope","daily_lock","validation_batch","run_context_v2"):
    try:
        out[t] = c.execute("SELECT count(*) FROM %s" % t).fetchone()[0]
    except Exception as e:
        out[t] = "ERR:%s" % e
print("FACTS_JSON " + json.dumps(out, ensure_ascii=False))
