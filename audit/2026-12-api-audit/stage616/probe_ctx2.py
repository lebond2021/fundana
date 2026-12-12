
import json, sqlite3, sys, os
sys.path.insert(0, '/app')
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
def rows(sql, args=()):
    try: return [dict(r) for r in conn.execute(sql, args)]
    except Exception as e: return [{'error': str(e)}]
out={}
out['run_context_v2_cols']=[r[1] for r in conn.execute("PRAGMA table_info(run_context_v2)")]
ctx = rows("SELECT * FROM run_context_v2 WHERE context_id=?", ('fb1f4b9a9d294d31010faafceec68d6b',))
out['ctx_row_keys'] = list(ctx[0].keys()) if ctx else None
out['ctx'] = ctx[0] if ctx else None
out['pub_assessment'] = rows("SELECT * FROM publication_assessment ORDER BY assessed_at DESC LIMIT 5")
out['recovery_point'] = rows("SELECT point_id, created_at, kind, path, total_bytes, schema_version, generation, verified, verified_at, protected, includes_raw, notes FROM recovery_point ORDER BY created_at DESC")
print(json.dumps(out, ensure_ascii=False, default=str)[:40000])
