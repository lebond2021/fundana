import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
print('== fund_buyable_daily next_open_date=2027-01-07 ==')
for r in cur.execute("""SELECT business_date, COUNT(*) n, COUNT(DISTINCT fcode) f, SUM(CASE WHEN buyable_state='confirmed_no' THEN 1 ELSE 0 END) no_state
 FROM fund_buyable_daily WHERE next_open_date='2027-01-07' GROUP BY business_date ORDER BY business_date"""):
    print(dict(r))
print('\n== distinct fcodes / overlap ==')
q = """SELECT COUNT(DISTINCT b.fcode) n,
 SUM(CASE WHEN f.first_seen_date='2026-12-08' THEN 1 ELSE 0 END) a_batch,
 SUM(CASE WHEN substr(f.name,-1,1)='T' THEN 1 ELSE 0 END) t_suffix,
 SUM(CASE WHEN l.lifecycle_state='UNKNOWN' THEN 1 ELSE 0 END) unknown_life,
 SUM(CASE WHEN NOT EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=b.fcode) THEN 1 ELSE 0 END) no_nav
 FROM (SELECT DISTINCT fcode FROM fund_buyable_daily WHERE next_open_date='2027-01-07') b
 JOIN fund f ON f.fcode=b.fcode LEFT JOIN fund_lifecycle_state l ON l.fcode=b.fcode"""
print(dict(cur.execute(q).fetchone()))
print('\n== status distribution of those rows (latest date) ==')
for r in cur.execute("""SELECT purchase_status, redemption_status, buyable_state, COUNT(*) n FROM fund_buyable_daily
 WHERE next_open_date='2027-01-07' AND business_date=(SELECT MAX(business_date) FROM fund_buyable_daily WHERE next_open_date='2027-01-07')
 GROUP BY 1,2,3 ORDER BY n DESC"""):
    print(dict(r))
print('\n== src_snapshot_status cols ==')
print([c[1] for c in cur.execute('PRAGMA table_info(src_snapshot_status)')])
print('\n== src_snapshot_status 2027-01-07 ==')
for r in cur.execute("""SELECT COUNT(*) n, COUNT(DISTINCT fcode) f, MIN(business_date) a, MAX(business_date) b FROM src_snapshot_status WHERE next_open_date='2027-01-07'"""):
    print(dict(r))
print('\n== src_snapshot_status sample ==')
for r in cur.execute("SELECT * FROM src_snapshot_status WHERE next_open_date='2027-01-07' LIMIT 5"):
    print(dict(r))
print('\n== unknown_lifecycle(314) with next_open_date 2027-01-07 ==')
print(cur.execute("""SELECT COUNT(DISTINCT f.fcode) FROM fund_lifecycle_state l JOIN fund f ON f.fcode=l.fcode
 WHERE l.lifecycle_state='UNKNOWN' AND EXISTS(SELECT 1 FROM fund_buyable_daily b WHERE b.fcode=l.fcode AND b.next_open_date='2027-01-07')""").fetchone()[0])
print('\n== 314 unknown: first_seen distribution ==')
for r in cur.execute("""SELECT f.first_seen_date, COUNT(*) n FROM fund_lifecycle_state l JOIN fund f ON f.fcode=l.fcode
 WHERE l.lifecycle_state='UNKNOWN' GROUP BY f.first_seen_date ORDER BY n DESC LIMIT 10"""):
    print(dict(r))
print('\n== 314 unknown: nav presence ==')
for r in cur.execute("""SELECT l.availability_state, COUNT(*) n FROM fund_lifecycle_state l WHERE l.lifecycle_state='UNKNOWN' GROUP BY 1"""):
    print(dict(r))
