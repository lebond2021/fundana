import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
print('== nav series 4 pairs ==')
for t,s in [('029946','004388'),('029947','009483'),('029949','009021'),('029951','003547')]:
    print('---',t,s)
    for x in cur.execute("""SELECT nav_date, fcode, unit_nav, acc_nav, growth_pct FROM fund_nav_daily WHERE fcode IN (?,?) AND nav_date>='2026-12-03' ORDER BY nav_date, fcode""",(t,s)):
        print(dict(x))
print('\n== fund_profile full_name for T sample ==')
for x in cur.execute("""SELECT fcode, full_name, mgr_fee_pct, trust_fee_pct, sales_fee_pct FROM fund_profile WHERE fcode IN ('029946','029947','029964','030013','030019','030029','031748','032437')"""):
    print(dict(x))
print('\n== fee rows presence T vs sibling ==')
print(dict(cur.execute("""SELECT SUM(CASE WHEN EXISTS(SELECT 1 FROM fund_fee_meta m WHERE m.fcode=f.fcode) THEN 1 ELSE 0 END) with_fee, COUNT(*) n FROM fund f WHERE f.first_seen_date='2026-12-08'""").fetchone()))
print('\n== sibling share_class family for 004388,017699,003329,003395 ==')
for x in cur.execute("""SELECT fcode, family_id, class_letter, is_primary FROM fund_share_class WHERE fcode IN ('004388','017699','003329','003395','009483')"""):
    print(dict(x))
print('\n== src_directory first date for 031942/031975/032010 and T sample ==')
for x in cur.execute("""SELECT code, MIN(business_date) mn, COUNT(*) n FROM src_directory WHERE code IN ('031942','031975','032010','029946','029964','030029') GROUP BY code"""):
    print(dict(x))
print('\n== fund_buyable_daily 2027-01-07 distinct codes ==')
for x in cur.execute("""SELECT COUNT(*) rows, COUNT(DISTINCT fcode) codes FROM fund_buyable_daily WHERE next_open_date='2027-01-07'"""):
    print(dict(x))
for x in cur.execute("""SELECT fcode, MIN(business_date) a, MAX(business_date) b, COUNT(*) n FROM fund_buyable_daily WHERE next_open_date='2027-01-07' GROUP BY fcode"""):
    print(dict(x))
print('\n== are those 8 in due universe? ==')
for x in cur.execute("""SELECT u.fcode, u.pool, u.included, u.lifecycle_state FROM universe_scope_v2 u WHERE u.context_id='fa94fec445ca93e832e239f00a77bf48' AND u.fcode IN (SELECT DISTINCT fcode FROM fund_buyable_daily WHERE next_open_date='2027-01-07')"""):
    print(dict(x))
