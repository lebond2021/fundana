
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
ASOF='2026-12-11'
gap="""('003572','003770','003868','006045','006083','006150','006326','006754','006846','006847','007315','010270','012168','012169','013670','013875','015362','016506','016576','016673','018684','022023','023953','024945','024946','027017','213907','470014','471014','017777','021921','531030','000108','000140','000160','000470','000582','001002','002343','005471','005792','021487','021834','022828','022872','026026','041009','051011','051016','051106','091002','100019','100036','100052','100059','100067','128012','161018','161020','161653','164903','202106','202109','485205','511080','519681','519684','519719','519724','519734','960040','006922','027265','027266','028987','028988','029492','029493','960034')"""
codes=[x.strip().strip("'") for x in gap.strip('()').split(',')]
out={}
for k in codes:
    fam=c.execute("select family_id,class_letter from fund_share_class where fcode=?",(k,)).fetchone()
    sib=[]
    if fam:
        sib=[dict(r) for r in c.execute("""
          select s.fcode,f.name,s.class_letter,
           (select count(*) from fund_nav_daily n where n.fcode=s.fcode) nav_rows,
           (select max(nav_date) from fund_nav_daily n where n.fcode=s.fcode) nav_last
          from fund_share_class s join fund f on f.fcode=s.fcode
          where s.family_id=? and s.fcode<>?""",(fam['family_id'],k))]
    out[k]={'family_id':fam['family_id'] if fam else None,'class_letter':fam['class_letter'] if fam else None,
            'siblings':sib,'sib_nav_on_asof':sum(1 for s in sib if s['nav_last']==ASOF),'n_sib':len(sib)}
json.dump(out, open('/tmp/l_fam79.json','w'), ensure_ascii=False)
print('codes', len(codes), 'families', sum(1 for v in out.values() if v['family_id']))
print('no family:', [k for k,v in out.items() if not v['family_id']])
print('with sib nav on asof:', sum(1 for v in out.values() if v['sib_nav_on_asof']>0))
