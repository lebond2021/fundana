import sqlite3, json
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
def q(s,p=()):
    return [dict(r) for r in c.execute(s,p)]
out = {}
out['fund_future'] = q("SELECT f.fcode, f.name, f.estab_date, f.first_seen_date, f.fund_status, (SELECT COUNT(*) FROM fund_nav_daily n WHERE n.fcode=f.fcode) nav_rows FROM fund f WHERE f.estab_date > '2026-12-12' ORDER BY f.estab_date, f.fcode")
out['fund_future_n'] = len(out['fund_future'])
out['jbgk_future'] = q("SELECT code, MAX(business_date) bd, estab_date FROM src_jbgk_profile WHERE estab_date > '2026-12-12' GROUP BY code ORDER BY estab_date, code")
out['jbgk_future_n'] = len(out['jbgk_future'])
out['fls_future'] = q("SELECT fcode, estab_date, lifecycle_state, availability_state FROM fund_lifecycle_state WHERE estab_date > '2026-12-12' ORDER BY estab_date, fcode")
out['fls_future_n'] = len(out['fls_future'])
out['estab_month_hist'] = q("SELECT substr(estab_date,1,7) m, COUNT(*) n FROM fund_lifecycle_state WHERE estab_date > '2026-11-30' GROUP BY 1 ORDER BY 1")
out['fund_estab_month_hist'] = q("SELECT substr(estab_date,1,7) m, COUNT(*) n FROM fund WHERE estab_date > '2026-11-30' GROUP BY 1 ORDER BY 1")
out['jbgk_dates_2027'] = q("SELECT estab_date, COUNT(DISTINCT code) n FROM src_jbgk_profile WHERE estab_date >= '2027-01-01' GROUP BY 1 ORDER BY 1")
out['nav_2027'] = q("SELECT COUNT(*) n FROM fund_nav_daily WHERE nav_date >= '2027-01-01'")
out['nav_1211'] = q("SELECT COUNT(*) n, COUNT(DISTINCT fcode) k FROM fund_nav_daily WHERE nav_date='2026-12-11'")
print(json.dumps(out, ensure_ascii=False, default=str))