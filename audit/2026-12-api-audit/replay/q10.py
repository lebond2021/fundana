import sqlite3, json
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory = sqlite3.Row
print('--- active by type_group')
for r in c.execute("select type_group, count(*) n from fund where coalesce(fund_status,'') not in ('liquidated','merged') group by type_group order by n desc"):
    print(dict(r))
print('--- first_seen 12-08', c.execute("select count(*) from fund where first_seen_date='2026-12-08'").fetchone()[0])
print('--- bond active', c.execute("select count(*) from fund where coalesce(fund_status,'') not in ('liquidated','merged') and type_group='bond'").fetchone()[0])
print('--- bond nav 12-07', c.execute("select count(distinct n.fcode) from fund_nav_daily n join fund f using(fcode) where n.nav_date='2026-12-07' and f.type_group='bond' and coalesce(f.fund_status,'') not in ('liquidated','merged')").fetchone()[0])
print('--- daily runs 12-04..12-08')
for r in c.execute("select run_id,status,started_at,notes from run where run_id like '%-daily-%' and started_at>='2026-12-04' order by started_at"):
    print(dict(r))
