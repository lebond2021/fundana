
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
for t in ['src_jbgk_profile','src_pzd_profile']:
    cols=[r[1] for r in c.execute('pragma table_info(%s)'%t)]
    n=c.execute('select count(*) from %s'%t).fetchone()[0]
    print(t,n,cols)
print()
print('== jbgk latest business_date ==', c.execute('select max(business_date), count(*) from src_jbgk_profile').fetchone()[:])
CTX='0b52fa3767a4f30ace88b1caea24aaae'
codes=[r['fcode'] for r in c.execute("select fcode from universe_scope_v2 where context_id=? and pool='monitor' order by fcode",(CTX,))]
print('== fund vs jbgk for 26 monitor ==')
q="""select f.fcode, f.name, f.estab_date fund_estab, f.first_seen_date, f.fund_status,
 (select p.estab_date from src_jbgk_profile p where p.code=f.fcode order by p.business_date desc limit 1) jbgk_estab,
 (select p.business_date from src_jbgk_profile p where p.code=f.fcode order by p.business_date desc limit 1) jbgk_bd,
 (select count(*) from fund_nav_daily n where n.fcode=f.fcode) nav_rows
 from fund f where f.fcode in (%s) order by f.estab_date, f.fcode""" % ','.join('?'*len(codes))
for r in c.execute(q, codes):
    print(dict(r))
