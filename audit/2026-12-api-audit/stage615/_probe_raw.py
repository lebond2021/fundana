
import sqlite3, json, gzip, os
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
row = c.execute("SELECT * FROM fetch_log WHERE run_id='20261211T213000-daily-4351d5' AND source_id='em_nav_snapshot'").fetchone()
print(dict(row))
sha = row['raw_sha256']
ro = c.execute("SELECT * FROM raw_object WHERE sha256=?", (sha,)).fetchone()
print({k:ro[k] for k in ro.keys()})
p = '/app/var/raw/sha256/' + sha[:2] + '/' + sha
print('path exists', os.path.exists(p), 'dir sample', os.listdir('/app/var/raw/sha256')[:5])
if os.path.exists(p):
    data = gzip.decompress(open(p,'rb').read())
    print('len', len(data))
    print(data[:600])
