import sqlite3, json, math
con=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); con.row_factory=sqlite3.Row; cur=con.cursor()
print('== 221 split: sibling / exact / none ==')
q="""WITH c AS (SELECT f.fcode,f.name FROM fund f WHERE f.first_seen_date='2026-12-08'
 AND NOT EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode))
SELECT
 (SELECT COUNT(*) FROM c) total,
 (SELECT COUNT(*) FROM c WHERE EXISTS(SELECT 1 FROM fund s WHERE s.fcode<>c.fcode AND s.name NOT LIKE '%T'
   AND s.name LIKE substr(c.name,1,length(c.name)-1)||'%'
   AND length(s.name) BETWEEN length(substr(c.name,1,length(c.name)-1)) AND length(substr(c.name,1,length(c.name)-1))+2)) sib,
 (SELECT COUNT(*) FROM c WHERE substr(c.name,-1,1)='T') t_suffix,
 (SELECT COUNT(*) FROM c WHERE substr(c.name,-1,1)<>'T') nont"""
print(dict(cur.execute(q).fetchone()))
print('\n== 221 no-sibling list ==')
q2="""WITH c AS (SELECT f.fcode,f.name FROM fund f WHERE f.first_seen_date='2026-12-08'
 AND NOT EXISTS(SELECT 1 FROM fund_nav_daily d WHERE d.fcode=f.fcode))
SELECT c.fcode,c.name FROM c WHERE NOT EXISTS(SELECT 1 FROM fund s WHERE s.fcode<>c.fcode AND s.name NOT LIKE '%T'
   AND s.name LIKE substr(c.name,1,length(c.name)-1)||'%'
   AND length(s.name) BETWEEN length(substr(c.name,1,length(c.name)-1)) AND length(substr(c.name,1,length(c.name)-1))+2)"""
for x in cur.execute(q2): print(dict(x))
print('\n== threshold table ==')
def pct(c,d): return round(100.0*c/d,2)
for cov,due in [(7720,7932),(7720,7958),(7720,7959),(7689,7932),(7689,7926)]:
    print(cov,due,pct(cov,due),'pass' if cov/due>=0.97 else 'FAIL')
print('max_due_7720',math.floor(7720/0.97),'max_due_7689',math.floor(7689/0.97))
print('\n== 221 dedup scenarios ==')
for keep in (0,6,10,15,221):
    d=7932+keep; print('keep',keep,'due',d,'pct',pct(7720,d))
