import sqlite3
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory=sqlite3.Row
print('total', c.execute("select count(*) from fund").fetchone()[0])
for r in c.execute("select substr(updated_at,1,10) d, fund_status, count(*) n from fund group by d, fund_status order by d desc limit 12"):
    print(dict(r))
print('--- active-clause by status')
for r in c.execute("select coalesce(fund_status,'(null)') s, count(*) n from fund group by s"):
    print(dict(r))
print('--- liquidated last_seen')
for r in c.execute("select substr(last_seen_date,1,10) d, count(*) n from fund where fund_status='liquidated' group by d order by n desc limit 5"):
    print(dict(r))
