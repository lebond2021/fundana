
import sqlite3, json, gzip, binascii
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
print('jbgk business_dates:', [(r['business_date'], r['n']) for r in c.execute("select business_date, count(*) n from src_jbgk_profile group by business_date order by business_date")])
for k in ['031128','031819','031992','031407']:
    r=c.execute("select code,business_date,observed_at,estab_date,raw_sha256 from src_jbgk_profile where code=? order by business_date desc limit 1",(k,)).fetchone()
    print(k, r['business_date'], r['observed_at'], r['estab_date'], r['raw_sha256'][:16])
    o=c.execute("select bytes_gz, raw_size, content_type, encoding, url, http_status, fetched_at, origin from raw_object where sha256=?",(r['raw_sha256'],)).fetchone()
    if not o:
        print('   no raw_object'); continue
    print('   raw:', o['raw_size'], o['content_type'], o['encoding'], o['url'], o['http_status'], o['fetched_at'], o['origin'])
    blob=o['bytes_gz']
    txt=None
    try:
        txt=gzip.decompress(blob).decode('utf-8','ignore')
    except Exception as e:
        print('   gzip failed:', type(e).__name__, 'first bytes', binascii.hexlify(bytes(blob)[:12]).decode())
        continue
    print('   decoded chars', len(txt), 'starts:', txt[:80].replace(chr(10),' '))
    i=txt.find(k)
    print('   code idx', i)
    if i>=0:
        print('   SNIP:', txt[max(0,i-500):i+300].replace(chr(10),' '))
