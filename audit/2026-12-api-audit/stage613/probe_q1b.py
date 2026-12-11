import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
print('== 20 samples of A ==')
rows = cur.execute("""SELECT f.fcode, f.name, f.type_text, f.estab_date, f.fund_status, f.identity_status,
 (SELECT COUNT(*) FROM fund_nav_daily d WHERE d.fcode=f.fcode) navn,
 (SELECT MIN(nav_date) FROM fund_nav_daily d WHERE d.fcode=f.fcode) fnav,
 (SELECT MAX(nav_date) FROM fund_nav_daily d WHERE d.fcode=f.fcode) lnav,
 l.lifecycle_state, l.availability_state
 FROM fund f LEFT JOIN fund_lifecycle_state l ON l.fcode=f.fcode
 WHERE f.first_seen_date='2026-12-08' ORDER BY f.fcode LIMIT 20""").fetchall()
for r in rows: print(json.dumps(dict(r), ensure_ascii=False))
print('\n== estab_date distribution in A ==')
for r in cur.execute("SELECT COALESCE(estab_date,'NULL') e, COUNT(*) n FROM fund WHERE first_seen_date='2026-12-08' GROUP BY e ORDER BY n DESC LIMIT 20"):
    print(dict(r))
print('\n== A: first/last nav dates distinct ==')
for r in cur.execute("""SELECT MIN(nav_date) a, MAX(nav_date) b, COUNT(DISTINCT fcode) n FROM fund_nav_daily WHERE fcode IN (SELECT fcode FROM fund WHERE first_seen_date='2026-12-08') GROUP BY nav_date ORDER BY nav_date"""):
    print(dict(r))
print('\n== A with nav: per-date counts ==')
for r in cur.execute("""SELECT d.nav_date, COUNT(*) n FROM fund_nav_daily d JOIN fund f ON f.fcode=d.fcode
 WHERE f.first_seen_date='2026-12-08' GROUP BY d.nav_date ORDER BY d.nav_date"""):
    print(dict(r))
print('\n== 293 has-nav: lifecycle evidence sample ==')
for r in cur.execute("""SELECT l.fcode, l.evidence FROM fund_lifecycle_state l JOIN fund f ON f.fcode=l.fcode
 WHERE f.first_seen_date='2026-12-08' AND l.availability_state='AVAILABLE' LIMIT 3"""):
    print(dict(r))
print('\n== 221 no-nav: lifecycle evidence sample ==')
for r in cur.execute("""SELECT l.fcode, l.evidence FROM fund_lifecycle_state l JOIN fund f ON f.fcode=l.fcode
 WHERE f.first_seen_date='2026-12-08' AND l.availability_state='NOT_CHECKED' LIMIT 3"""):
    print(dict(r))
