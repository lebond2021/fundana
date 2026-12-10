import sqlite3, json, gzip
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
row = c.execute("select url, http_status, fetched_at, bytes_gz, raw_size, content_type, encoding from raw_object where sha256 like '775ed21d%'").fetchone()
meta = {k: row[k] for k in ('url','http_status','fetched_at','raw_size','content_type','encoding')}
print("META", json.dumps(meta, ensure_ascii=False))
b = bytes(row['bytes_gz'])
try:
    body = gzip.decompress(b)
    ok = True
except Exception as e:
    body = b; ok = False
print("GZIP", ok, "LEN", len(body))
txt = body.decode('utf-8', 'replace')
print("PREFIX", txt[:120].replace(chr(10),' '))
try:
    data = json.loads(txt)
except Exception as e:
    data = None
    print("JSONFAIL", str(e)[:120])
if isinstance(data, dict):
    print("KEYS", list(data.keys())[:10])
    items = data.get('data') or data.get('Datas') or data.get('result',{}).get('data')
    print("N", len(items) if hasattr(items,'__len__') else None)
    if isinstance(items, list) and items:
        print("ITEM0", json.dumps(items[0], ensure_ascii=False)[:600])
        for it in items:
            if str(it.get('FCODE') or it.get('code')) == '000003':
                print("HIT", json.dumps(it, ensure_ascii=False))
                break
