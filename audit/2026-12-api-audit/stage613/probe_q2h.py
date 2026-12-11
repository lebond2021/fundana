import sqlite3, json
con=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); con.row_factory=sqlite3.Row; cur=con.cursor()
AT="t.first_seen_date='2026-12-08'"
BASE="substr(t.name,1,length(t.name)-1)"
print('== robust sibling (base + <=2 char suffix, not T) ==')
print(dict(cur.execute(f"""SELECT COUNT(*) n FROM fund t WHERE {AT} AND substr(t.name,-1,1)='T' AND EXISTS(
 SELECT 1 FROM fund s WHERE s.fcode<>t.fcode AND s.name<>t.name AND s.name NOT LIKE '%T'
 AND s.name LIKE {BASE}||'%'
 AND length(s.name) BETWEEN length({BASE}) AND length({BASE})+2)""").fetchone()))
print('\n== variable T mirror breakdown (t_n>=2 and distinct>1) ==')
q=f"""
WITH t AS (SELECT f.fcode, f.name FROM fund f WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T'),
pair AS (SELECT t.fcode tf,
 (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date AND b.unit_nav=a.unit_nav WHERE a.fcode=t.fcode) eq,
 (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date WHERE a.fcode=t.fcode) cm,
 (SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=t.fcode) tn,
 (SELECT COUNT(DISTINCT unit_nav) FROM fund_nav_daily WHERE fcode=t.fcode) d
 FROM t JOIN fund s ON s.fcode=(SELECT f2.fcode FROM fund f2 WHERE f2.fcode<>t.fcode
   AND (f2.name=substr(t.name,1,length(t.name)-1) OR f2.name=substr(t.name,1,length(t.name)-1)||'A') AND f2.name NOT LIKE '%T'
   ORDER BY CASE WHEN substr(f2.name,-1,1)='A' THEN 0 ELSE 1 END, f2.fcode LIMIT 1))
SELECT CASE WHEN cm=0 THEN 'no_common' WHEN eq=cm THEN 'all_equal' WHEN 1.0*eq/cm>=0.8 THEN 'ge80' WHEN 1.0*eq/cm>=0.5 THEN 'ge50' ELSE 'lt50' END k, COUNT(*) n
FROM pair WHERE tn>=2 AND d>1 GROUP BY k ORDER BY n DESC"""
for x in cur.execute(q): print(dict(x))
print('\n== variable T total ==')
print(dict(cur.execute("""SELECT COUNT(*) n FROM fund f WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T' AND (SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=f.fcode)>=2 AND (SELECT COUNT(DISTINCT unit_nav) FROM fund_nav_daily WHERE fcode=f.fcode)>1""").fetchone()))
print('\n== T with nav ==')
print(dict(cur.execute("""SELECT COUNT(*) n FROM fund f WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T' AND EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode)""").fetchone()))
print('\n== 029956 family members ==')
for x in cur.execute("SELECT fcode,name,estab_date FROM fund WHERE name LIKE '鹏华中证同业存单AAA指数7天持有期%'"):
    print(dict(x))
