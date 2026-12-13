import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
codes=[r[0] for r in c.execute("select fcode from fund_lifecycle_state where lifecycle_state='NOT_EFFECTIVE'")] 
import sys
codes=json.loads(sys.argv[1]) if len(sys.argv)>1 else codes
out={}
for f in codes:
    fam=c.execute("select family_id from fund_share_class where fcode=?",(f,)).fetchone()
    fid=fam['family_id'] if fam else None
    sibs=[]
    if fid:
        for s in c.execute("select sc.fcode,sc.class_letter,(select count(*) from fund_nav_daily n where n.fcode=sc.fcode) nr,(select max(nav_date) from fund_nav_daily n where n.fcode=sc.fcode) nl from fund_share_class sc where sc.family_id=? and sc.fcode<>?",(fid,f)):
            sibs.append({'fcode':s['fcode'],'cls':s['class_letter'],'nr':s['nr'],'nl':s['nl']})
    out[f]={'family':fid,'sibs':sibs,'sib_on_asof':sum(1 for s in sibs if s['nl']=='2026-12-11'),'sib_any_nav':sum(1 for s in sibs if s['nr']>0)}
print(json.dumps(out,ensure_ascii=False))