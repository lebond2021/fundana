
import sqlite3, json, gzip
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
print("RAWOBJ_COLS", [r[1] for r in c.execute("PRAGMA table_info(raw_object)")])
sha = 'a32a08ffeb166e682debb6496afc4577588dd4d22daef68546671b0bd337e53c'
ro = c.execute("SELECT * FROM raw_object WHERE sha256=?", (sha,)).fetchone()
d = dict(ro)
for k,v in d.items():
    print("  ", k, type(v).__name__, (len(v) if isinstance(v,(bytes,str)) else v))
blob = None
for k,v in d.items():
    if isinstance(v, bytes) and len(v) > 1000:
        blob = v; print("BLOB FIELD", k)
if blob:
    print("MAGIC", blob[:4].hex())
    try:
        txt = gzip.decompress(blob).decode('utf-8','replace')
        print("GZIP OK", len(txt))
    except Exception as e:
        print("GZIP FAIL", type(e).__name__)
        try:
            txt = blob.decode('utf-8','replace'); print("PLAIN", len(txt))
        except Exception as e2:
            txt = ''
    print("HEAD:", txt[:400].replace(chr(10),' | '))
