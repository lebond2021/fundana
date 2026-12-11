
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
CTX='fa94fec445ca93e832e239f00a77bf48'
print('--- scope unknown pool: first_seen distribution ---')
for r in c.execute("""SELECT f.first_seen_date, count(*) n,
   sum(CASE WHEN f.name LIKE '%T' THEN 1 ELSE 0 END) t_end,
   sum(CASE WHEN s.estab_date IS NULL OR s.estab_date='' THEN 1 ELSE 0 END) no_estab
   FROM universe_scope_v2 s LEFT JOIN fund f ON f.fcode=s.fcode
   WHERE s.context_id=? AND s.pool='unknown' GROUP BY 1 ORDER BY n DESC""",(CTX,)):
    print(tuple(r))
print('--- all 12-08 first_seen in scope (any pool) ---')
for r in c.execute("""SELECT s.pool, s.disclosure_expected, count(*) n, sum(CASE WHEN f.name LIKE '%T' THEN 1 ELSE 0 END) t_end
   FROM universe_scope_v2 s LEFT JOIN fund f ON f.fcode=s.fcode
   WHERE s.context_id=? AND f.first_seen_date='2026-12-08' GROUP BY 1,2""",(CTX,)):
    print(tuple(r))
print('--- sample names unknown pool ---')
for r in c.execute("""SELECT s.fcode,f.name,f.first_seen_date,s.estab_date,s.last_nav_date,s.nav_on_date
   FROM universe_scope_v2 s LEFT JOIN fund f ON f.fcode=s.fcode WHERE s.context_id=? AND s.pool='unknown' LIMIT 12""",(CTX,)):
    print(tuple(r))
print('--- fund_lifecycle_state for unknown pool: state/dist ---')
for r in c.execute("""SELECT l.lifecycle_state,l.disclosure_state,l.availability_state,count(*) 
   FROM universe_scope_v2 s LEFT JOIN fund_lifecycle_state l ON l.fcode=s.fcode
   WHERE s.context_id=? AND s.pool='unknown' GROUP BY 1,2,3""",(CTX,)):
    print(tuple(r))
print('--- scope: pool x nav_on_date x last_nav null ---')
for r in c.execute("""SELECT pool, nav_on_date, count(*), sum(CASE WHEN last_nav_date IS NULL OR last_nav_date='' THEN 1 ELSE 0 END) no_last
   FROM universe_scope_v2 WHERE context_id=? GROUP BY 1,2""",(CTX,)):
    print(tuple(r))
print('--- lifecycle_state enum in scope ---')
for r in c.execute("SELECT lifecycle_state, pool, count(*) FROM universe_scope_v2 WHERE context_id=? GROUP BY 1,2 ORDER BY 3 DESC",(CTX,)):
    print(tuple(r))
