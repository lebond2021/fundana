import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
CTX='fa94fec445ca93e832e239f00a77bf48'
print('== 3 late-nav funds values ==')
for x in cur.execute("""SELECT fcode, nav_date, unit_nav, acc_nav, growth_pct FROM fund_nav_daily WHERE fcode IN ('031942','031975','032010') ORDER BY fcode, nav_date"""):
    print(dict(x))
print('\n== 514 company distribution top10 ==')
for x in cur.execute("""SELECT company_name, COUNT(*) n FROM fund WHERE first_seen_date='2026-12-08' GROUP BY 1 ORDER BY n DESC LIMIT 10"""):
    print(dict(x))
print('distinct companies', cur.execute("SELECT COUNT(DISTINCT company_name) FROM fund WHERE first_seen_date='2026-12-08'").fetchone()[0])
print('\n== universe no-nav count ==')
print(dict(cur.execute("""SELECT COUNT(*) n FROM universe_scope_v2 u WHERE u.context_id=? AND u.included=1 AND NOT EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=u.fcode)""",(CTX,)).fetchone()))
print(dict(cur.execute("""SELECT pool, COUNT(*) n FROM universe_scope_v2 u WHERE u.context_id=? AND u.included=1 AND NOT EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=u.fcode) GROUP BY pool""",(CTX,)).fetchall()[0]) if False else '')
for x in cur.execute("""SELECT pool, COUNT(*) n FROM universe_scope_v2 u WHERE u.context_id=? AND u.included=1 AND NOT EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=u.fcode) GROUP BY pool""",(CTX,)):
    print(dict(x))
print('\n== 31 flat screening T list ==')
for x in cur.execute("""SELECT f.fcode, f.name, u.pool FROM fund f JOIN universe_scope_v2 u ON u.fcode=f.fcode AND u.context_id=?
 WHERE f.first_seen_date='2026-12-08' AND u.pool='screening'
 AND f.fcode IN (SELECT fcode FROM fund_nav_daily GROUP BY fcode HAVING MIN(unit_nav)=1.0 AND MAX(unit_nav)=1.0) ORDER BY f.fcode""",(CTX,)):
    print(dict(x))
print('\n== 6 flat should_disclose ==')
for x in cur.execute("""SELECT f.fcode, f.name FROM fund f JOIN universe_scope_v2 u ON u.fcode=f.fcode AND u.context_id=?
 WHERE f.first_seen_date='2026-12-08' AND u.pool='should_disclose'
 AND f.fcode IN (SELECT fcode FROM fund_nav_daily GROUP BY fcode HAVING MIN(unit_nav)=1.0 AND MAX(unit_nav)=1.0)"""):
    print(dict(x))
