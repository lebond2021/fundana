import sqlite3, gzip, json, os, re
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
r = conn.execute("SELECT code, raw_sha256 FROM src_pzd_profile WHERE code='003155' ORDER BY business_date DESC LIMIT 1").fetchone()
print(dict(r))
sha = r["raw_sha256"]
path = "/app/var/raw/sha256/%s/%s.gz" % (sha[:2], sha)
print("exists", os.path.exists(path))
if os.path.exists(path):
    txt = gzip.open(path, "rt", encoding="utf-8", errors="ignore").read()
    print("len", len(txt), "unitMoney hits", txt.count("unitMoney"))
