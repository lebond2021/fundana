import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
print('== mirror ratio distribution for 255 variable T ==')
q = """
WITH t AS (SELECT f.fcode, f.name FROM fund f WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T'),
pair AS (
 SELECT t.fcode tf, t.name tn, s.fcode sf, s.name sn, s.estab_date s_estab,
  (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date AND b.unit_nav=a.unit_nav WHERE a.fcode=t.fcode) eq,
  (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date WHERE a.fcode=t.fcode) cm,
  (SELECT COUNT(DISTINCT unit_nav) FROM fund_nav_daily WHERE fcode=t.fcode) d
 FROM t JOIN fund s ON s.fcode=(SELECT f2.fcode FROM fund f2 WHERE f2.fcode<>t.fcode
   AND (f2.name=substr(t.name,1,length(t.name)-1) OR f2.name=substr(t.name,1,length(t.name)-1)||'A') AND f2.name NOT LIKE '%T'
   ORDER BY CASE WHEN substr(f2.name,-1,1)='A' THEN 0 ELSE 1 END, f2.fcode LIMIT 1))
SELECT CASE WHEN cm=0 THEN 'no_common' WHEN eq=cm THEN 'all_equal' WHEN 1.0*eq/cm>=0.8 THEN 'ge80' WHEN 1.0*eq/cm>=0.5 THEN 'ge50' ELSE 'lt50' END k, COUNT(*) n
FROM pair WHERE NOT(d=1) GROUP BY k
"""
for x in cur.execute(q): print(dict(x))
print('\n== 15-row sample: variable T, prefer all_equal ==')
q2 = """
WITH t AS (SELECT f.fcode, f.name FROM fund f WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T'),
pair AS (
 SELECT t.fcode tf, t.name tn, s.fcode sf, s.name sn, s.estab_date s_estab,
  (SELECT MIN(nav_date) FROM fund_nav_daily WHERE fcode=t.fcode) t_first,
  (SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=t.fcode) t_n,
  (SELECT COUNT(DISTINCT unit_nav) FROM fund_nav_daily WHERE fcode=t.fcode) t_d,
  (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date AND b.unit_nav=a.unit_nav WHERE a.fcode=t.fcode) eq,
  (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date WHERE a.fcode=t.fcode) cm,
  sc.family_id t_fam, ssc.family_id s_fam,
  hp.lockup_type, hp.effective_days
 FROM t JOIN fund s ON s.fcode=(SELECT f2.fcode FROM fund f2 WHERE f2.fcode<>t.fcode
   AND (f2.name=substr(t.name,1,length(t.name)-1) OR f2.name=substr(t.name,1,length(t.name)-1)||'A') AND f2.name NOT LIKE '%T'
   ORDER BY CASE WHEN substr(f2.name,-1,1)='A' THEN 0 ELSE 1 END, f2.fcode LIMIT 1)
 LEFT JOIN fund_share_class sc ON sc.fcode=t.fcode
 LEFT JOIN fund_share_class ssc ON ssc.fcode=s.fcode
 LEFT JOIN fund_holding_policy hp ON hp.fcode=t.fcode)
SELECT * FROM pair WHERE NOT(t_d=1) ORDER BY (eq=cm) DESC, tf LIMIT 15
"""
for x in cur.execute(q2): print(dict(x))
print('\n== 4 exact-name cases ==')
for x in cur.execute("""SELECT t.fcode tf, t.name tn, s.fcode sf, s.name sn, s.estab_date, ssc.family_id,
 (SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=t.fcode) t_n,
 (SELECT COUNT(DISTINCT unit_nav) FROM fund_nav_daily WHERE fcode=t.fcode) t_d
 FROM fund t JOIN fund s ON s.name=substr(t.name,1,length(t.name)-1)
 LEFT JOIN fund_share_class ssc ON ssc.fcode=s.fcode
 WHERE t.first_seen_date='2026-12-08' AND substr(t.name,-1,1)='T'"""):
    print(dict(x))
print('\n== flat T sample 5 ==')
for x in cur.execute("""SELECT f.fcode, f.name, (SELECT COUNT(*) FROM fund_nav_daily d WHERE d.fcode=f.fcode) n,
 (SELECT unit_nav FROM fund_nav_daily d WHERE d.fcode=f.fcode ORDER BY nav_date LIMIT 1) v,
 (SELECT MIN(nav_date) FROM fund_nav_daily d WHERE d.fcode=f.fcode) fd
 FROM fund f WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T'
 AND f.fcode IN (SELECT fcode FROM fund_nav_daily GROUP BY fcode HAVING MIN(unit_nav)=1.0 AND MAX(unit_nav)=1.0) LIMIT 6"""):
    print(dict(x))
