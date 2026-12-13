
import sqlite3, json, gzip, re, html as H
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
codes=['031128','031215','031234','031238','031279','031391','031402','031407','031449','031748','031759','031770','031780','031819','031820','031846','031887','031928','031952','031972','031992','032168','032212','031940']
def cell_after(txt, label, span=260):
    i=txt.find(label)
    if i<0: return None
    seg=txt[i:i+span]
    # strip tags
    plain=re.sub(r'<[^>]+>','|',seg)
    plain=H.unescape(plain)
    plain=re.sub(r'\|+','|',plain).strip('|')
    return plain[:160]
out={}
for k in codes:
    r=c.execute("select raw_sha256, estab_date from src_jbgk_profile where code=? order by business_date desc limit 1",(k,)).fetchone()
    blob=c.execute("select bytes_gz from raw_object where sha256=?",(r['raw_sha256'],)).fetchone()[0]
    txt=gzip.decompress(blob).decode('utf-8','ignore')
    est=cell_after(txt,'成立日期')
    out[k]={'db_estab':r['estab_date'],'html_estab':est}
    print(k, '| db:', r['estab_date'], '| html:', est)
json.dump(out, open('/tmp/l_html_estab.json','w'), ensure_ascii=False)
