import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
CTX='fa94fec445ca93e832e239f00a77bf48'
print('== 314 unknown breakdown ==')
for r in cur.execute("""SELECT lifecycle_state, disclosure_state, availability_state, COUNT(*) n FROM fund_lifecycle_state WHERE lifecycle_state='UNKNOWN' GROUP BY 1,2,3"""):
    print(dict(r))
print('\n== 314 unknown first_seen distribution ==')
for r in cur.execute("""SELECT f.first_seen_date, COUNT(*) n, SUM(CASE WHEN NOT EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode) THEN 1 ELSE 0 END) no_nav
 FROM fund_lifecycle_state l JOIN fund f ON f.fcode=l.fcode WHERE l.lifecycle_state='UNKNOWN' GROUP BY f.first_seen_date ORDER BY n DESC"""):
    print(dict(r))
print('\n== 514 fund_status / identity ==')
for r in cur.execute("""SELECT fund_status, identity_status, COUNT(*) n FROM fund WHERE first_seen_date='2026-12-08' GROUP BY 1,2"""):
    print(dict(r))
print('\n== 514 by pool x nav ==')
for r in cur.execute("""SELECT COALESCE(u.pool,'NONE') pool,
 SUM(CASE WHEN EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode) THEN 1 ELSE 0 END) has_nav,
 SUM(CASE WHEN NOT EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode) THEN 1 ELSE 0 END) no_nav,
 COUNT(*) n
 FROM fund f LEFT JOIN universe_scope_v2 u ON u.fcode=f.fcode AND u.context_id=? WHERE f.first_seen_date='2026-12-08' GROUP BY pool""", (CTX,)):
    print(dict(r))
print('\n== T(507) by pool x nav ==')
for r in cur.execute("""SELECT COALESCE(u.pool,'NONE') pool,
 SUM(CASE WHEN EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode) THEN 1 ELSE 0 END) has_nav,
 SUM(CASE WHEN NOT EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode) THEN 1 ELSE 0 END) no_nav,
 COUNT(*) n
 FROM fund f LEFT JOIN universe_scope_v2 u ON u.fcode=f.fcode AND u.context_id=? WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T' GROUP BY pool""", (CTX,)):
    print(dict(r))
print('\n== non-T 7 funds ==')
for r in cur.execute("""SELECT f.fcode,f.name,f.type_text,f.estab_date,
 (SELECT COUNT(*) FROM fund_nav_daily d WHERE d.fcode=f.fcode) navn,
 (SELECT COUNT(*) FROM fund_share_class s WHERE s.fcode=f.fcode) sc
 FROM fund f WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)<>'T'"""):
    print(dict(r))
print('\n== src_snapshot_status 2027-01-07 distinct codes ==')
for r in cur.execute("""SELECT COUNT(*) rows, COUNT(DISTINCT code) codes, MIN(business_date) a, MAX(business_date) b FROM src_snapshot_status WHERE next_open_date='2027-01-07'"""):
    print(dict(r))
print('\n== src_snapshot_status codes sample ==')
for r in cur.execute("""SELECT code, name, business_date, purchase_status, next_open_date FROM src_snapshot_status WHERE next_open_date='2027-01-07' GROUP BY code ORDER BY code LIMIT 15"""):
    print(dict(r))
print('\n== do those codes overlap A? ==')
print(cur.execute("""SELECT COUNT(DISTINCT s.code) FROM src_snapshot_status s JOIN fund f ON f.fcode=s.code
 WHERE s.next_open_date='2027-01-07' AND f.first_seen_date='2026-12-08'""").fetchone()[0])
print('\n== schema: any maturity-ish column ==')
for t in [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")]:
    for c in cur.execute(f'PRAGMA table_info("{t}")'):
        if any(k in (c[1] or '').lower() for k in ('matur','due','expire','end_date','open_date')):
            print(t, c[1], c[2])
