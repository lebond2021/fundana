import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
print('== A nav funds: flat 1.0 vs variable ==')
q = """
WITH n AS (SELECT fcode, COUNT(*) c, MIN(unit_nav) mn, MAX(unit_nav) mx, MIN(nav_date) fd, MAX(nav_date) ld FROM fund_nav_daily GROUP BY fcode)
SELECT CASE WHEN n.mn=1.0 AND n.mx=1.0 THEN 'flat_1.0' ELSE 'variable' END k,
 COUNT(*) funds, SUM(n.c) rows
FROM fund f JOIN n ON n.fcode=f.fcode WHERE f.first_seen_date='2026-12-08' GROUP BY k
"""
for x in cur.execute(q): print(dict(x))
print('\n== T only: flat vs variable ==')
q2 = """
WITH n AS (SELECT fcode, COUNT(*) c, MIN(unit_nav) mn, MAX(unit_nav) mx FROM fund_nav_daily GROUP BY fcode)
SELECT CASE WHEN n.mn=1.0 AND n.mx=1.0 THEN 'flat_1.0' ELSE 'variable' END k, COUNT(*) funds
FROM fund f JOIN n ON n.fcode=f.fcode WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T' GROUP BY k
"""
for x in cur.execute(q2): print(dict(x))
print('\n== flat T by pool ==')
q3 = """
WITH n AS (SELECT fcode, MIN(unit_nav) mn, MAX(unit_nav) mx FROM fund_nav_daily GROUP BY fcode)
SELECT u.pool, COUNT(*) n FROM fund f JOIN n ON n.fcode=f.fcode LEFT JOIN universe_scope_v2 u ON u.fcode=f.fcode AND u.context_id='fa94fec445ca93e832e239f00a77bf48'
WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T' AND n.mn=1.0 AND n.mx=1.0 GROUP BY u.pool
"""
for x in cur.execute(q3): print(dict(x))
print('\n== variable T: how many mirror sibling on all common days ==')
q4 = """
WITH n AS (SELECT fcode, MIN(unit_nav) mn, MAX(unit_nav) mx FROM fund_nav_daily GROUP BY fcode)
SELECT COUNT(*) variable_t FROM fund f JOIN n ON n.fcode=f.fcode
WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T' AND NOT(n.mn=1.0 AND n.mx=1.0)
"""
print(dict(cur.execute(q4).fetchone()))
print('\n== 032320 flat? ==')
for x in cur.execute("SELECT nav_date, unit_nav, acc_nav, growth_pct FROM fund_nav_daily WHERE fcode='032320' ORDER BY nav_date"):
    print(dict(x))
print('\n== distribution of distinct unit_nav per A fund ==')
q5 = """
WITH n AS (SELECT fcode, COUNT(DISTINCT unit_nav) d FROM fund_nav_daily GROUP BY fcode)
SELECT n.d, COUNT(*) funds FROM fund f JOIN n ON n.fcode=f.fcode WHERE f.first_seen_date='2026-12-08' GROUP BY n.d ORDER BY n.d
"""
for x in cur.execute(q5): print(dict(x))
print('\n== flat-1.0 funds in screening: do they count as covered? sample scope rows ==')
for x in cur.execute("""SELECT u.fcode, u.pool, u.nav_on_date, u.disclosure_expected, u.lifecycle_state FROM universe_scope_v2 u
 WHERE u.context_id='fa94fec445ca93e832e239f00a77bf48' AND u.fcode IN ('029946','029947','029964','030013')"""):
    print(dict(x))
