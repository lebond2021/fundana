
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
tabs=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
print("TABLES", len(tabs))
print(json.dumps(tabs, ensure_ascii=False))
print("=== publication all ===")
for row in c.execute("SELECT publication_id, run_id, generation, created_at, nav_as_of, metric_as_of, context_id, status FROM publication ORDER BY generation DESC LIMIT 8"):
    print(tuple(row))
print("=== schema_migration ===")
try:
    print([r[1] for r in c.execute("PRAGMA table_info(schema_migration)")])
    for row in c.execute("SELECT * FROM schema_migration ORDER BY rowid DESC LIMIT 5"):
        print(tuple(row))
except Exception as e:
    print("ERR", e)
