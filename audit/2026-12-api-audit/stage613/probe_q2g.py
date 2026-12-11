import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
print('== share_class letter distribution ==')
for x in cur.execute("SELECT class_letter, COUNT(*) n FROM fund_share_class GROUP BY 1 ORDER BY n DESC"):
    print(dict(x))
print('\n== T rows not in 514 ==')
for x in cur.execute("""SELECT COUNT(*) n FROM fund_share_class s WHERE s.class_letter='T' AND s.fcode NOT IN (SELECT fcode FROM fund WHERE first_seen_date='2026-12-08')"""):
    print(dict(x))
print('\n== 6 flat should_disclose ==')
for x in cur.execute("""SELECT f.fcode, f.name FROM fund f JOIN universe_scope_v2 u ON u.fcode=f.fcode AND u.context_id=?
 WHERE f.first_seen_date='2026-12-08' AND u.pool='should_disclose'
 AND f.fcode IN (SELECT fcode FROM fund_nav_daily GROUP BY fcode HAVING MIN(unit_nav)=1.0 AND MAX(unit_nav)=1.0)""",('fa94fec445ca93e832e239f00a77bf48',)):
    print(dict(x))
print('\n== flat 37 managers (via name prefix) ==')
for x in cur.execute("""SELECT substr(f.name,1,instr(f.name,'')) nm, COUNT(*) FROM fund f WHERE f.fcode IN (SELECT fcode FROM fund_nav_daily GROUP BY fcode HAVING MIN(unit_nav)=1.0 AND MAX(unit_nav)=1.0) AND f.first_seen_date='2026-12-08' GROUP BY 1 LIMIT 5"""):
    print(dict(x))
print('\n== 514 code range ==')
print(dict(cur.execute("SELECT MIN(fcode) a, MAX(fcode) b FROM fund WHERE first_seen_date='2026-12-08'").fetchone()))
print('\n== 507 T code range / 7 non-T ==')
print(dict(cur.execute("SELECT MIN(fcode) a, MAX(fcode) b, COUNT(*) n FROM fund WHERE first_seen_date='2026-12-08' AND substr(name,-1,1)='T'").fetchone()))
