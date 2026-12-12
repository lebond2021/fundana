import json, sqlite3, sys

PROD = 'file:/app/var/db/fundana.db?mode=ro'
PRE = 'file:/backup/20261212T122759-pre-1.0.27/fundana.db?mode=ro'

def conn(uri):
    c = sqlite3.connect(uri, uri=True)
    c.row_factory = sqlite3.Row
    return c

out = {}
p = conn(PROD)
pre = conn(PRE)

out['screen_pick_cols'] = [r['name'] for r in p.execute("PRAGMA table_info(screen_pick)")]
out['screen_pick_rows'] = p.execute("SELECT COUNT(*) n FROM screen_pick").fetchone()['n']

def holdings(db, code):
    rows = db.execute("SELECT report_period, COUNT(*) n, ROUND(SUM(pct_nav),4) alloc FROM fund_holding_bond"
                      " WHERE fcode=? GROUP BY report_period ORDER BY report_period", (code,)).fetchall()
    return [dict(r) for r in rows]

out['472007_pre'] = holdings(pre, '472007')
out['472007_prod'] = holdings(p, '472007')
print(json.dumps(out, ensure_ascii=False, indent=1))
