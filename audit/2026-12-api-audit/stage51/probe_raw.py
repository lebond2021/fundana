import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
out = {}
out['raw_cols'] = [r[1] for r in c.execute("PRAGMA table_info(raw_object)")]
out['raw_row'] = [dict(r) for r in c.execute("select * from raw_object where sha256 like '775ed21d%' limit 2")]
print(json.dumps(out, ensure_ascii=False, indent=1, default=str)[:3000])
