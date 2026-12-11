import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
cur = con.cursor()
tabs = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
hits = []
for t in tabs:
    cols = [c[1] for c in cur.execute(f'PRAGMA table_info("{t}")') if (c[2] or '').upper() in ('TEXT','') or 'CHAR' in (c[2] or '').upper()]
    if not cols: continue
    where = " OR ".join([f'CAST("{c}" AS TEXT) LIKE ?' for c in cols])
    params = ['%2027-01-07%']*len(cols)
    try:
        n = cur.execute(f'SELECT COUNT(*) FROM "{t}" WHERE {where}', params).fetchone()[0]
    except Exception as e:
        print('ERR', t, e); continue
    if n:
        # per-column
        per = {}
        for c in cols:
            try:
                m = cur.execute(f'SELECT COUNT(*) FROM "{t}" WHERE CAST("{c}" AS TEXT) LIKE ?', ('%2027-01-07%',)).fetchone()[0]
                if m: per[c]=m
            except Exception: pass
        hits.append({'table': t, 'rows': n, 'cols': per})
print(json.dumps(hits, ensure_ascii=False, indent=1))
print('TOTAL tables with hits:', len(hits), 'rows:', sum(h['rows'] for h in hits))
