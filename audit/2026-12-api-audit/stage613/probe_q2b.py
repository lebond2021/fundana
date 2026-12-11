import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
AS_OF='2026-12-10'
print('== A funds whose first nav is 2026-12-10 (reconcile 224->221) ==')
for x in cur.execute("""SELECT f.fcode, f.name, MIN(d.nav_date) mn, COUNT(*) n FROM fund f JOIN fund_nav_daily d ON d.fcode=f.fcode
 WHERE f.first_seen_date='2026-12-08' GROUP BY f.fcode HAVING mn='2026-12-10'"""):
    print(dict(x))

print('\n== replicate pending rule: n<5 and (estab within 90 or first_seen within 30) ==')
q = """
WITH nav AS (SELECT fcode, COUNT(*) n, MIN(nav_date) mn, MAX(nav_date) mx FROM fund_nav_daily GROUP BY fcode)
SELECT
 SUM(CASE WHEN COALESCE(nav.n,0) < 5 AND (
      (f.estab_date IS NOT NULL AND julianday(?) - julianday(f.estab_date) <= 90)
   OR (f.first_seen_date IS NOT NULL AND julianday(?) - julianday(f.first_seen_date) <= 30)
 ) THEN 1 ELSE 0 END) pending_rule,
 SUM(CASE WHEN COALESCE(nav.n,0) < 5 AND f.first_seen_date='2026-12-08' AND (julianday(?) - julianday(f.first_seen_date)) <= 30 THEN 1 ELSE 0 END) pending_1208,
 COUNT(*) total
FROM fund f LEFT JOIN nav ON nav.fcode=f.fcode
WHERE f.fund_status='active' AND NOT EXISTS(SELECT 1 FROM fund_lifecycle fl WHERE fl.fcode=f.fcode AND fl.status='liquidated')
"""
print(dict(cur.execute(q,(AS_OF,AS_OF,AS_OF)).fetchone()))

print('\n== 221 pending boundary check: days since first_seen on 2027-01-07 and 2027-01-08 ==')
print('2027-01-07 minus 2026-12-08 =', cur.execute("SELECT julianday('2027-01-07')-julianday('2026-12-08')").fetchone()[0])
print('2027-01-08 minus 2026-12-08 =', cur.execute("SELECT julianday('2027-01-08')-julianday('2026-12-08')").fetchone()[0])

print('\n== T vs sibling fee comparison (20 pairs) ==')
q2 = """
SELECT t.fcode tf, t.name tn, s.fcode sf, s.name sn,
  tf.sales_fee_pct t_sales, sf.sales_fee_pct s_sales,
  tf.mgr_fee_pct t_mgr, sf.mgr_fee_pct s_mgr,
  tf.trust_fee_pct t_trust, sf.trust_fee_pct s_trust,
  t.estab_date t_estab, s.estab_date s_estab
FROM fund t
JOIN fund s ON s.fcode = (
  SELECT f2.fcode FROM fund f2
  WHERE f2.fcode <> t.fcode
    AND (f2.name = substr(t.name,1,length(t.name)-1) OR f2.name = substr(t.name,1,length(t.name)-1)||'A')
    AND f2.name NOT LIKE '%T'
  ORDER BY CASE WHEN substr(f2.name,-1,1)='A' THEN 0 ELSE 1 END, f2.fcode LIMIT 1)
LEFT JOIN fund_fee_meta tf ON tf.fcode=t.fcode
LEFT JOIN fund_fee_meta sf ON sf.fcode=s.fcode
WHERE t.first_seen_date='2026-12-08' AND substr(t.name,-1,1)='T'
LIMIT 20
"""
for x in cur.execute(q2):
    print(dict(x))
