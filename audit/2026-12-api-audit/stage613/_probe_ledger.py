import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
c = con.cursor()
try:
    rows = c.execute("select point_id, kind, path, created_at, total_bytes, schema_version, generation, verified, protected, includes_raw from recovery_point order by created_at").fetchall()
except Exception as e:
    rows = []
    print(json.dumps({"error": str(e)}, ensure_ascii=False))
print(json.dumps([dict(r) for r in rows], ensure_ascii=False, default=str))
con.close()
