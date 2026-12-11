
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print('--- src_zqcc 2026Q3 by observed_at ---')
for r in c.execute("SELECT substr(observed_at,1,10) d,count(*),count(DISTINCT code) FROM src_zqcc_holding WHERE report_period='2026Q3' GROUP BY 1 ORDER BY 1"):
    print(tuple(r))
print('total', c.execute("SELECT count(*) FROM src_zqcc_holding WHERE report_period='2026Q3'").fetchone()[0])
print('--- by period + observed ---')
for r in c.execute("SELECT report_period,substr(observed_at,1,10),count(*) FROM src_zqcc_holding WHERE report_period IN ('2026Q2','2026Q3') GROUP BY 1,2 ORDER BY 1,2"):
    print(tuple(r))
print('--- raw_object kinds ---')
print([x[1] for x in c.execute("PRAGMA table_info(raw_object)")])
for r in c.execute("SELECT kind,count(*) FROM raw_object GROUP BY 1 ORDER BY 2 DESC LIMIT 15"):
    print(tuple(r))
