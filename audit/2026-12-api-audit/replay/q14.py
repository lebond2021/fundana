import sqlite3
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory = sqlite3.Row
print('null type_text', c.execute("select count(*) from fund where type_text is null or type_text=''").fetchone()[0])
print('by type_text prefix (active)')
for r in c.execute("select substr(type_text,1,4) p, count(*) n from fund where coalesce(fund_status,'') not in ('liquidated','merged') group by p order by n desc limit 10"):
    print(dict(r))
print('nav 12-07 joined active+type', c.execute("select count(distinct n.fcode) from fund_nav_daily n join fund f using(fcode) where n.nav_date='2026-12-07' and f.type_text like '债券%' and coalesce(f.fund_status,'') not in ('liquidated','merged')").fetchone()[0])
print('active like 债券%', c.execute("select count(*) from fund where type_text like '债券%' and coalesce(fund_status,'') not in ('liquidated','merged')").fetchone()[0])
print('active all', c.execute("select count(*) from fund where coalesce(fund_status,'') not in ('liquidated','merged')").fetchone()[0])
