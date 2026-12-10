import sqlite3
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory = sqlite3.Row
print('nav_daily cols:', [r[1] for r in c.execute("pragma table_info(fund_nav_daily)")])
print('--- counts per date')
for r in c.execute("select nav_date, count(distinct fcode) n from fund_nav_daily where nav_date>='2026-11-25' group by nav_date order by nav_date"):
    print(dict(r))
print('--- fund active', c.execute("select count(*) from fund where coalesce(fund_status,'') not in ('liquidated','merged')").fetchone()[0])
print('--- publication cols:', [r[1] for r in c.execute("pragma table_info(publication)")])
for r in c.execute("select * from publication order by rowid desc limit 2"):
    d=dict(r); print({k:v for k,v in d.items() if k in ('generation','publication_id','nav_as_of','status','created_at','committed_at','run_id')})
