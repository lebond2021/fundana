import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
CTX='fa94fec445ca93e832e239f00a77bf48'
print('== fund_coverage cols ==', [c[1] for c in cur.execute('PRAGMA table_info(fund_coverage)')])
print('rows', cur.execute('SELECT COUNT(*) FROM fund_coverage').fetchone()[0])
cols=[c[1] for c in cur.execute('PRAGMA table_info(fund_coverage)')]
print(cur.execute('SELECT * FROM fund_coverage LIMIT 3').fetchall())
print('\n== fund_coverage context distribution ==')
if 'context_id' in cols:
    for x in cur.execute("SELECT context_id, COUNT(*) n FROM fund_coverage GROUP BY 1 ORDER BY n DESC LIMIT 5"):
        print(dict(x))
print('\n== by_class keys summary ==')
pj = json.loads(cur.execute("SELECT pools_json FROM run_context_v2 WHERE context_id=?", (CTX,)).fetchone()[0])
for k in pj:
    v=pj[k]
    if isinstance(v,(str,int,float,bool)) or v is None:
        print(k,'=',v)
    else:
        print(k,':', json.dumps(v, ensure_ascii=False)[:800])
