
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
def q(sql,a=()): return [dict(r) for r in c.execute(sql,a)]
print('--- 后端-named with nav>0')
for r in q("""select f.fcode,f.name,(select count(*) from fund_nav_daily n where n.fcode=f.fcode) n
from fund f where (f.name like '%后端%') and (select count(*) from fund_nav_daily n where n.fcode=f.fcode)>0"""): print(r)
print('--- 后端 total/nav0')
print(q("""select count(*) tot, sum(case when (select count(*) from fund_nav_daily n where n.fcode=f.fcode)=0 then 1 else 0 end) zero
from fund f where f.name like '%后端%'"""))
print('--- the 7 non-后端 non-960 in no_nav_never')
seven=['005471','005792','021487','021834','022828','022872','026026']
for k in seven:
    r=q("select fcode,name,estab_date,first_seen_date,fund_status from fund where fcode=?",(k,))
    fam=q("select family_id,class_letter,is_primary from fund_share_class where fcode=?",(k,))
    sib=[]
    if fam:
        sib=q("""select s.fcode,f.name,s.class_letter,(select count(*) from fund_nav_daily n where n.fcode=s.fcode) n,
        (select max(nav_date) from fund_nav_daily n where n.fcode=s.fcode) last
        from fund_share_class s join fund f on f.fcode=s.fcode where s.family_id=? and s.fcode!=?""",(fam[0]['family_id'],k))
    jb=q("select business_date,estab_date from src_jbgk_profile where code=? order by business_date desc limit 3",(k,))
    pz=q("select business_date,nav_points from src_pzd_profile where code=? order by business_date desc limit 2",(k,))
    lc=q("select lifecycle_state,disclosure_state,availability_state,estab_date,evidence from fund_lifecycle_state where fcode=?",(k,))
    ly=q("select status,effective_date,reason,source from fund_lifecycle where fcode=?",(k,))
    print(k, r, '| fam', fam, '| sib', sib, '| jbgk', jb, '| pzd', pz, '| lc', lc, '| lifecy', ly)
print('--- the 8 unknown gap')
eight=['006922','027265','027266','028987','028988','029492','029493','960034']
for k in eight:
    r=q("select fcode,name,estab_date,first_seen_date,fund_status from fund where fcode=?",(k,))
    fam=q("select family_id,class_letter from fund_share_class where fcode=?",(k,))
    sib=[]
    if fam:
        sib=q("""select s.fcode,f.name,s.class_letter,(select count(*) from fund_nav_daily n where n.fcode=s.fcode) n,
        (select max(nav_date) from fund_nav_daily n where n.fcode=s.fcode) last
        from fund_share_class s join fund f on f.fcode=s.fcode where s.family_id=? and s.fcode!=?""",(fam[0]['family_id'],k))
    jb=q("select count(*) n from src_jbgk_profile where code=?",(k,))
    pz=q("select count(*) n from src_pzd_profile where code=?",(k,))
    lc=q("select lifecycle_state,disclosure_state,evidence from fund_lifecycle_state where fcode=?",(k,))
    print(k, r, '| fam', fam, '| sib', sib, '| jbgk_n', jb, '| pzd_n', pz, '| lc', lc)
