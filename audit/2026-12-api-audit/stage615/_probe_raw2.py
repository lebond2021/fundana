
import sqlite3, json, gzip, os
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
row = c.execute("SELECT source_id,key,url,http_status,business_ok,status,raw_sha256 FROM fetch_log WHERE run_id='20261211T213000-daily-4351d5' AND source_id='em_nav_snapshot'").fetchone()
print("FETCHLOG", json.dumps(dict(row), ensure_ascii=False))
sha = row['raw_sha256']
ro = c.execute("SELECT sha256,bytes_gz,raw_size,content_type,encoding,url,http_status,origin FROM raw_object WHERE sha256=?", (sha,)).fetchone()
print("RAWOBJ", json.dumps(dict(ro), ensure_ascii=False))
for p in ('/app/var/raw/sha256/' + sha[:2] + '/' + sha, '/app/var/raw/' + sha):
    print("TRY", p, os.path.exists(p))
    if os.path.exists(p):
        b = open(p,'rb').read()
        print("BYTES", len(b), "MAGIC", b[:4].hex())
        try:
            d = gzip.decompress(b)
            print("GZIP_OK", len(d), "HEAD", d[:120].decode('utf-8','replace').replace(chr(10),' | '))
        except Exception as e:
            print("GZIP_FAIL", type(e).__name__, str(e)[:100])
