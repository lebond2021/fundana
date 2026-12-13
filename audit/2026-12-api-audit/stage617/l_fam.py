
import sqlite3, json, gzip
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
codes=['031128','031215','031234','031238','031279','031391','031402','031407','031449','031748','031759','031770','031780','031819','031820','031846','031887','031928','031952','031972','031992','032168','032212','031940']
print('== family siblings (same family_id) ==')
for k in codes:
    fam=c.execute("select family_id from fund_share_class where fcode=?",(k,)).fetchone()
    if not fam: continue
    sib=c.execute("""select s.fcode, s.class_letter, f.name, f.estab_date, f.first_seen_date,
       (select count(*) from fund_nav_daily n where n.fcode=s.fcode) nav_rows
       from fund_share_class s left join fund f on f.fcode=s.fcode
       where s.family_id=? order by f.estab_date, s.fcode""",(fam['family_id'],)).fetchall()
    print(k, fam['family_id'])
    for r in sib:
        print('   ', r['fcode'], r['class_letter'], r['name'], r['estab_date'], r['first_seen_date'], 'nav=%d'%r['nav_rows'])
