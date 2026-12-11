import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cols = [r[1] for r in conn.execute("PRAGMA table_info(recovery_point)")]
print("cols", cols)
rows = [dict(r) for r in conn.execute("SELECT * FROM recovery_point ORDER BY created_at")]
print("n", len(rows))
for r in rows:
    print(json.dumps({k: r[k] for k in r if k in ("id","path","label","protected","includes_raw","schema_version","generation","bytes","valid","created_at","retired_at","retire_reason","kind")}, ensure_ascii=False))
