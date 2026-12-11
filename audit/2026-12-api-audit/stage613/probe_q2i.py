import sqlite3, json
con=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); con.row_factory=sqlite3.Row; cur=con.cursor()
print('== latest src_snapshot_status for 8 T/A pairs ==')
pairs=[('029964','017699'),('030019','003329'),('030021','003327'),('030067','007252'),('030068','006670'),('030107','003376'),('030110','017314'),('029977','019929'),('029946','004388'),('029956','014437')]
for t,a in pairs:
    for c in (t,a):
        r=cur.execute("""SELECT code,name,business_date,fee_pct,min_purchase,purchase_status,redemption_status,next_open_date,flag_code,unit_nav
          FROM src_snapshot_status WHERE code=? ORDER BY business_date DESC, observed_at DESC LIMIT 1""",(c,)).fetchone()
        print(dict(r) if r else (c,'NO SRC'))
    print('---')
print('\n== 15 variable T with no strict sibling ==')
q="""WITH t AS (SELECT f.fcode,f.name FROM fund f WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T')
SELECT t.fcode,t.name,(SELECT COUNT(*) FROM fund_nav_daily d WHERE d.fcode=t.fcode) tn,
 (SELECT COUNT(DISTINCT unit_nav) FROM fund_nav_daily d WHERE d.fcode=t.fcode) dv
FROM t WHERE tn>=2 AND dv>1 AND NOT EXISTS(SELECT 1 FROM fund s WHERE s.fcode<>t.fcode AND s.name NOT LIKE '%T'
 AND (s.name=substr(t.name,1,length(t.name)-1) OR s.name=substr(t.name,1,length(t.name)-1)||'A'))"""
for x in cur.execute(q): print(dict(x))
print('\n== 26 lt50 samples (T vs A) ==')
q2="""WITH t AS (SELECT f.fcode,f.name FROM fund f WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T'),
pair AS (SELECT t.fcode tf,t.name tn,s.fcode sf,s.name sn,
 (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date AND b.unit_nav=a.unit_nav WHERE a.fcode=t.fcode) eq,
 (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date WHERE a.fcode=t.fcode) cm
 FROM t JOIN fund s ON s.fcode=(SELECT f2.fcode FROM fund f2 WHERE f2.fcode<>t.fcode AND (f2.name=substr(t.name,1,length(t.name)-1) OR f2.name=substr(t.name,1,length(t.name)-1)||'A') AND f2.name NOT LIKE '%T' ORDER BY CASE WHEN substr(f2.name,-1,1)='A' THEN 0 ELSE 1 END, f2.fcode LIMIT 1))
SELECT * FROM pair WHERE cm>0 AND 1.0*eq/cm<0.5 ORDER BY 1.0*eq/cm LIMIT 26"""
for x in cur.execute(q2): print(dict(x))
