import json, sqlite3
def conn(u):
    c = sqlite3.connect(u, uri=True); c.row_factory = sqlite3.Row; return c
pre = conn('file:/backup/20261211T074346-daily/fundana.db?mode=ro')
p = conn('file:/app/var/db/fundana.db?mode=ro')
codes = ['016662', '003039', '003040', '002807', '006896']
out = {}
for code in codes:
    def rows(db):
        r = db.execute("SELECT report_period, COUNT(*) n, ROUND(SUM(pct_nav),4) alloc FROM fund_holding_bond"
                       " WHERE fcode=? AND report_period IN ('2026Q3','2026Q2') GROUP BY report_period"
                       " ORDER BY report_period DESC", (code,)).fetchall()
        return [dict(x) for x in r]
    out[code] = {'pre_1211': rows(pre), 'now': rows(p)}
out['over100'] = p.execute("SELECT COUNT(*) n FROM (SELECT fcode FROM fund_holding_bond"
                           " WHERE report_period=(SELECT MAX(report_period) FROM fund_holding_bond)"
                           " GROUP BY fcode HAVING SUM(pct_nav)>100)").fetchone()['n']
print(json.dumps(out, ensure_ascii=False, indent=1))
