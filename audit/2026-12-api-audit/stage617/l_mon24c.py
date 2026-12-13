
import sqlite3, json, gzip, re, html as H
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
codes=['031128','031215','031234','031238','031279','031391','031402','031407','031449','031748','031759','031770','031780','031819','031820','031846','031887','031928','031940','031952','031972','031992','032168','032212']
def plain(txt):
    t=re.sub(r'(?is)<(script|style).*?</\1>',' ',txt)
    t=re.sub(r'<[^>]+>','|',t); t=H.unescape(t); return re.sub(r'[ \t\r]+',' ',t)
def grab(p,label):
    m=re.search(label+r'\s*[：:]\s*[|\s]*([^|<\n]{1,40})', p)
    if m: return m.group(1).strip()
    m=re.search(label+r'\s*[|\s]+([^|<\n]{1,40})', p)
    return m.group(1).strip() if m else None
out=[]
for k in codes:
    jb=c.execute("select business_date,estab_date,raw_sha256 from src_jbgk_profile where code=? order by business_date desc limit 1",(k,)).fetchone()
    f=c.execute("select name,estab_date,first_seen_date,fund_status from fund where fcode=?",(k,)).fetchone()
    sc=c.execute("select class_letter from fund_share_class where fcode=?",(k,)).fetchone()
    n=c.execute("select count(*) n, max(nav_date) l from fund_nav_daily where fcode=?",(k,)).fetchone()
    ro=c.execute("select url,fetched_at,http_status,origin from raw_object where sha256=?",(jb['raw_sha256'],)).fetchone()
    p=plain(gzip.decompress(c.execute("select bytes_gz from raw_object where sha256=?",(jb['raw_sha256'],)).fetchone()[0]).decode('utf-8','ignore'))
    out.append({'fcode':k,'name':f['name'],'class_letter':sc['class_letter'] if sc else None,
      'fund_estab':f['estab_date'],'supplier_estab':jb['estab_date'],'supplier_business_date':jb['business_date'],
      'raw_url':ro['url'],'raw_fetched_at':ro['fetched_at'],'raw_http':ro['http_status'],'raw_origin':ro['origin'],
      'html_estab':grab(p,'成立日期'),'html_manager':grab(p,'基金经理'),'html_scale':grab(p,'资产规模'),
      'first_seen':f['first_seen_date'],'fund_status':f['fund_status'],'nav_rows':n['n'],'nav_last':n['l']})
json.dump(out, open('/tmp/l_mon24c.json','w'), ensure_ascii=False)
from collections import Counter
print('estab match:', sum(1 for o in out if o['html_estab']==o['supplier_estab']),'/',len(out))
print('mgr:', Counter([o['html_manager'] for o in out]))
print('scale:', Counter([o['html_scale'] for o in out]))
print(json.dumps(out[0],ensure_ascii=False))
