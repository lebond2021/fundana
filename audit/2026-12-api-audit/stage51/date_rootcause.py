import sqlite3, json, gzip, re
from collections import Counter
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row

def parse_status_body(raw):
    txt = gzip.decompress(bytes(raw)).decode('utf-8','replace')
    i = txt.find('{')
    lit = txt[i:]
    # lenient: JS object with unquoted keys
    lit = re.sub(r'([{,])\s*([A-Za-z_][A-Za-z0-9_]*)\s*:', lambda m: m.group(1)+'"'+m.group(2)+'":', lit)
    obj = json.loads(lit)
    out = {}
    for row in obj.get('datas') or []:
        if not isinstance(row, list) or len(row) < 5:
            continue
        code = str(row[0]).strip()
        out[code] = (str(row[3]).strip() if row[3] is not None else None,
                     str(row[4]).strip() if row[4] is not None else None)
    return out, obj.get('showday'), obj.get('record')

snaps = c.execute("select raw_sha256, count(*) n from src_snapshot_status where business_date='2026-12-08' group by raw_sha256 order by n desc").fetchall()
print("SHAS", [(r['raw_sha256'][:12], r['n']) for r in snaps])
rows = {r['code']: r for r in c.execute("select code, unit_nav, nav_date_md, raw_sha256, observed_at from src_snapshot_status where business_date='2026-12-08'")}
total = {'date_mismatch':0,'value_mismatch':0,'both':0,'match':0,'code_missing':0,'no_raw':0}
samples = []
raw_cache = {}
for s in snaps:
    sha = s['raw_sha256']
    if not sha: continue
    r = c.execute("select bytes_gz from raw_object where sha256=?", (sha,)).fetchone()
    if not r:
        print("NORAW", sha[:12], s['n']); continue
    parsed, showday, record = parse_status_body(r['bytes_gz'])
    raw_cache[sha] = parsed
    print("RAW", sha[:12], "rows", len(parsed), "showday", showday, "record", record)
    for code, (v, d) in parsed.items():
        if code not in rows: continue
        db = rows[code]
        if db['raw_sha256'] != sha: continue
        dv = (db['unit_nav'] or '').strip()
        dd = (db['nav_date_md'] or '').strip()
        vm = (v or '') != dv
        dm = (d or '') != dd
        if vm and dm: total['both'] += 1
        elif vm: total['value_mismatch'] += 1
        elif dm: total['date_mismatch'] += 1
        else: total['match'] += 1
        if dm and len(samples) < 8:
            samples.append({'code': code, 'db_value': dv, 'db_date': dd, 'raw_value': v, 'raw_date': d})
print("TOTAL", total)
print("SAMPLES", json.dumps(samples, ensure_ascii=False))
# 07:30 snapshot still in raw_object?
for r in c.execute("select sha256, fetched_at, url from raw_object where url like '%Fund_JJJZ_Data%' order by fetched_at desc limit 6"):
    print("RAWLIST", r['sha256'][:12], r['fetched_at'])
