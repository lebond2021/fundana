import json, sqlite3

def conn(uri):
    c = sqlite3.connect(uri, uri=True); c.row_factory = sqlite3.Row; return c
p = conn('file:/app/var/db/fundana.db?mode=ro')
pre = conn('file:/backup/20261212T122759-pre-1.0.27/fundana.db?mode=ro')

def rows(db, code):
    return [dict(r) for r in db.execute(
        "SELECT report_period, COUNT(*) n, ROUND(SUM(pct_nav),4) alloc FROM fund_holding_bond"
        " WHERE fcode=? GROUP BY report_period ORDER BY report_period DESC LIMIT 4", (code,))]

def detail(db, code, period):
    return [dict(r) for r in db.execute(
        "SELECT bond_code, bond_name, pct_nav, bond_class FROM fund_holding_bond"
        " WHERE fcode=? AND report_period=? ORDER BY pct_nav DESC", (code, period))]

out = {'prod_last': rows(pre and p, '472007'), 'pre_last': rows(pre, '472007')}
per_prod = out['prod_last'][0]['report_period'] if out['prod_last'] else None
per_pre = out['pre_last'][0]['report_period'] if out['pre_last'] else None
out['prod_detail'] = detail(p, '472007', per_prod) if per_prod else []
out['pre_detail'] = detail(pre, '472007', per_pre) if per_pre else []
print(json.dumps(out, ensure_ascii=False, indent=1))
