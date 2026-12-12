import sqlite3, json
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
def q(sql, args=()):
    return [dict(r) for r in c.execute(sql, args)]
out = {}
out['fund_cols'] = [r['name'] for r in q('PRAGMA table_info(fund)')]
out['fls_cols'] = [r['name'] for r in q('PRAGMA table_info(fund_lifecycle_state)')]
out['jbgk_cols'] = [r['name'] for r in q('PRAGMA table_info(src_jbgk_profile)')]
out['counts'] = {
 'fund': q('SELECT COUNT(*) n FROM fund')[0]['n'],
 'fls': q('SELECT COUNT(*) n FROM fund_lifecycle_state')[0]['n'],
 'jbgk_rows': q('SELECT COUNT(*) n FROM src_jbgk_profile')[0]['n'],
 'jbgk_codes': q('SELECT COUNT(DISTINCT code) n FROM src_jbgk_profile')[0]['n'],
 'nav_codes': q('SELECT COUNT(DISTINCT fcode) n FROM fund_nav_daily')[0]['n'],
}
out['fls_dist'] = q('SELECT lifecycle_state,disclosure_state,availability_state,COUNT(*) n FROM fund_lifecycle_state GROUP BY 1,2,3 ORDER BY n DESC')
out['jbgk_dates'] = q('SELECT business_date, COUNT(*) n, COUNT(DISTINCT code) c FROM src_jbgk_profile GROUP BY 1 ORDER BY 1 DESC LIMIT 5')
out['fund_estab_null'] = q("SELECT SUM(CASE WHEN estab_date IS NULL OR estab_date='' THEN 1 ELSE 0 END) nul, COUNT(*) n FROM fund")[0]
out['fund_firstseen'] = q('SELECT first_seen_date, COUNT(*) n FROM fund GROUP BY 1 ORDER BY 1 DESC LIMIT 12')
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))