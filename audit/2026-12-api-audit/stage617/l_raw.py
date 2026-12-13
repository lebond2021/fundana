
import sqlite3, json, gzip, re
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
print('jbgk distinct business_date:', [dict(r) for r in c.execute("select business_date, count(*) n from src_jbgk_profile group by business_date order by business_date")])
print()
for k in ['031128','031819','031992']:
    r=c.execute("select code,business_date,observed_at,estab_date,raw_sha256 from src_jbgk_profile where code=? order by business_date desc limit 1",(k,)).fetchone()
    print(k, dict(r))
    sha=r['raw_sha256']
    o=c.execute("select sha256, bytes_gz, raw_size, content_type, encoding, url, http_status, fetched_at, origin from raw_object where sha256=?",(sha,)).fetchone()
    print('   raw_object:', dict(o) if o else None)
    if o:
        blob=c.execute("select bytes_gz from raw_object where sha256=?",(sha,)).fetchone()[0]
        try:
            txt=gzip.decompress(blob).decode('utf-8', 'ignore')
        except Exception as e:
            txt=blob.decode('utf-8','ignore') if isinstance(blob,(bytes,bytearray)) else str(blob)
        print('   decoded len', len(txt), 'head:', txt[:200].replace('\n',' '))
        i=txt.find(k)
        print('   snippet around code:', txt[max(0,i-400):i+400].replace('\n',' ') if i>=0 else 'CODE NOT FOUND')
    print()
