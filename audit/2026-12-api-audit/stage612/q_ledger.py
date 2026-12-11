import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
rows = [dict(r) for r in c.execute("SELECT point_id,kind,path,created_at,schema_version,generation,verified,protected,includes_raw FROM recovery_point ORDER BY created_at DESC")]
print(json.dumps(rows, ensure_ascii=False, indent=1))
