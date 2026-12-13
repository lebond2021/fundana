
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
for t in ['fund_family','fund_share_class','raw_object','raw_evidence_gap']:
    cols=[r[1] for r in c.execute('pragma table_info(%s)'%t)]
    n=c.execute('select count(*) from %s'%t).fetchone()[0]
    print(t,n,cols)
print()
codes=['031128','031215','031234','031238','031279','031391','031402','031407','031449','031748','031759','031770','031780','031819','031820','031846','031887','031928','031952','031972','031992','032168','032212','031940']
print('== jbgk history (estab per business_date) ==')
for k in codes[:6]+['031819','031407']:
    rows=c.execute("select business_date, estab_date, observed_at from src_jbgk_profile where code=? order by business_date",(k,)).fetchall()
    print(k, [(r['business_date'], r['estab_date']) for r in rows])
print()
print('== fund_share_class for these codes ==')
for k in codes:
    rows=c.execute("select * from fund_share_class where fcode=?",(k,)).fetchall()
    for r in rows: print(k, dict(r))
print()
print('== fund_family membership ==')
for k in codes:
    rows=c.execute("select * from fund_family where fcode=?",(k,)).fetchall()
    for r in rows: print(k, dict(r))
