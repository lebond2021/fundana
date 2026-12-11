
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
CTX='fa94fec445ca93e832e239f00a77bf48'
print('--- names ending T (unknown pool, 12-08) ---')
for r in c.execute("""SELECT s.fcode,f.name FROM universe_scope_v2 s JOIN fund f ON f.fcode=s.fcode
  WHERE s.context_id=? AND s.pool='unknown' AND f.first_seen_date='2026-12-08' AND f.name LIKE '%T' LIMIT 10""",(CTX,)):
    print(tuple(r))
print('--- names NOT ending T (unknown pool, 12-08) ---')
for r in c.execute("""SELECT s.fcode,f.name FROM universe_scope_v2 s JOIN fund f ON f.fcode=s.fcode
  WHERE s.context_id=? AND s.pool='unknown' AND f.first_seen_date='2026-12-08' AND f.name NOT LIKE '%T' LIMIT 10""",(CTX,)):
    print(tuple(r))
print('--- disclosure_state / availability_state enums ---')
for r in c.execute("SELECT disclosure_state, availability_state, lifecycle_state, count(*) FROM fund_lifecycle_state GROUP BY 1,2,3 ORDER BY 4 DESC"):
    print(tuple(r))
print('--- estab_date +30 = 2027-01-07 candidates (estab 2026-12-08) ---')
print(c.execute("SELECT count(*) FROM fund WHERE estab_date='2026-12-08'").fetchone()[0])
print('--- funds estab in 2026-12 (any) ---')
for r in c.execute("SELECT estab_date,count(*) FROM fund WHERE estab_date LIKE '2026-12%' GROUP BY 1 ORDER BY 1"):
    print(tuple(r))
print('--- B3: scope rows with no last_nav ---')
for r in c.execute("SELECT pool, count(*) FROM universe_scope_v2 WHERE context_id=? AND (last_nav_date IS NULL OR last_nav_date='') GROUP BY 1",(CTX,)):
    print(tuple(r))
print('--- 12-08 first_seen across all fund table ---')
print(c.execute("SELECT count(*) FROM fund WHERE first_seen_date='2026-12-08'").fetchone()[0])
print('--- by_class lifecycle_pending details: who are 360 ---')
print('scope pending+? ', [tuple(r) for r in c.execute("SELECT pool,count(*) FROM universe_scope_v2 WHERE context_id=? GROUP BY 1",(CTX,))])
