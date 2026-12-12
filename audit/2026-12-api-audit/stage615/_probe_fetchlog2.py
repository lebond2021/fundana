
import sqlite3, json
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
print('-- tx_nav_batch keys sample --')
for r in c.execute("SELECT key, status, business_ok, http_status, substr(url,1,90) u FROM fetch_log WHERE run_id='20261211T213000-daily-4351d5' AND source_id='tx_nav_batch' LIMIT 5"):
    print(dict(r))
print('-- dj_nav_paged keys sample --')
for r in c.execute("SELECT key, status, substr(url,1,90) u FROM fetch_log WHERE run_id='20261211T213000-daily-4351d5' AND source_id='dj_nav_paged' LIMIT 3"):
    print(dict(r))
print('-- em_pzd keys sample --')
for r in c.execute("SELECT key, status, substr(url,1,80) u FROM fetch_log WHERE run_id='20261211T213000-daily-4351d5' AND source_id='em_pzd' LIMIT 3"):
    print(dict(r))
print('-- evidence on 12-11 for funds lacking row? impossible; check 12-10 evidence mix --')
for r in c.execute("SELECT date_evidence, COUNT(*) n FROM fund_nav_daily WHERE nav_date='2026-12-10' GROUP BY 1"):
    print(dict(r))
print('-- fund_nav_daily rows 12-10 total', c.execute("SELECT COUNT(*) FROM fund_nav_daily WHERE nav_date='2026-12-10'").fetchone()[0])
print('-- nav_source mix 12-11 --')
for r in c.execute("SELECT nav_source, COUNT(*) n FROM fund_nav_daily WHERE nav_date='2026-12-11' GROUP BY 1"):
    print(dict(r))
