
import sqlite3, json, os
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
print("cols:", [r[1] for r in c.execute("PRAGMA table_info(raw_object)")])
rows = [dict(r) for r in c.execute("SELECT sha256, length(bytes_gz) lg, raw_size, content_type, encoding, url, http_status, fetched_at FROM raw_object ORDER BY fetched_at DESC LIMIT 3")]
print(json.dumps(rows, ensure_ascii=False, indent=1, default=str))
print("null_bytes:", c.execute("SELECT COUNT(*) FROM raw_object WHERE bytes_gz IS NULL").fetchone()[0],
      "zero:", c.execute("SELECT COUNT(*) FROM raw_object WHERE length(bytes_gz)=0").fetchone()[0])
d = '/app/var/raw'
print("rawdir exists:", os.path.isdir(d))
if os.path.isdir(d):
    ent = os.listdir(d)[:5]
    print("sample entries:", ent)
    for e in ent[:2]:
        p = os.path.join(d, e)
        print(e, os.path.isdir(p), os.path.getsize(p) if os.path.isfile(p) else "-")
