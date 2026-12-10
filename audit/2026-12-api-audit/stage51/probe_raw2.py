import sqlite3, json, gzip
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
row = c.execute("select url, http_status, fetched_at, bytes_gz, raw_size, content_type, encoding from raw_object where sha256 like '775ed21d%'").fetchone()
print('META', dict(row) if row else None)
if row:
    b = row['bytes_gz']
    if isinstance(b, str): b = b.encode('latin-1')
    try:
        body = gzip.decompress(b)
    except Exception as e:
        body = b
        print('GZIP_FAIL', e)
    print('LEN', len(body))
    txt = body.decode('utf-8', 'replace')
    print('HEAD', txt[:400])
    # locate 000003
    i = txt.find('000003')
    print('IDX', i)
    print('CTX', txt[max(0,i-300):i+400] if i>0 else 'NA')
