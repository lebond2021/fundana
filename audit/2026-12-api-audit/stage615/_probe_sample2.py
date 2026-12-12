
import sqlite3, json, sys, gzip, time, urllib.request, collections, re
from pathlib import Path
sys.path.insert(0, '/app')
from fundana import config, universe, coverage_policy
from fundana.fetch import parsers

def log(*a): print(' '.join(str(x) for x in a), file=sys.stderr)
RID='20261211T213000-daily-4351d5'; BD='2026-12-11'; PREV='2026-12-10'
conn=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); conn.row_factory=sqlite3.Row
cfg=config.load_config(Path('/app'))
pools=universe.build_pools(conn,cfg,BD,'bond')
rows=coverage_policy.classify_funds(conn,cfg,BD,BD,types='bond',pools=pools)
gap=[r for r in rows if r['due'] and not (r['nav_on_date'] and r['evidence_kind']!='unproven')]
snap_sha=conn.execute("SELECT raw_sha256 FROM fetch_log WHERE run_id=? AND source_id='em_nav_snapshot'",(RID,)).fetchone()[0]
ro=conn.execute("SELECT fetched_at,raw_size,url FROM raw_object WHERE sha256=?",(snap_sha,)).fetchone()
raw=gzip.decompress(conn.execute("SELECT bytes_gz FROM raw_object WHERE sha256=?",(snap_sha,)).fetchone()[0]).decode('utf-8','replace')
srows=parsers.parse_nav_snapshot(raw)['rows']
snap={r['code']:r for r in srows}
nulls=sum(1 for r in srows if r.get('unit_nav') is None)
log('snapshot fetched_at',ro['fetched_at'],'raw_size',ro['raw_size'],'rows',len(srows),'unit_null',nulls)
pass

def has_hist(f): return conn.execute("SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=?",(f,)).fetchone()[0]

def shape(f,name):
    if name and '(后端)' in name: return 'phantom_backend'
    if re.match(r'^(15|16|50|51|52|56|58)\d{4}$', f): return 'exchange_traded'
    if name and ('定开' in name or '定期开放' in name or '持有' in name or '封闭' in name): return 'periodic_open'
    return 'other'

comp=collections.Counter()
for r in gap:
    f=str(r['fcode']); nm=conn.execute("SELECT name FROM fund WHERE fcode=?",(f,)).fetchone()
    nm=nm['name'] if nm else None
    if r['nav_on_date'] and r['evidence_kind']=='unproven': b='row_unproven'
    elif f not in snap: b='not_listed'
    elif (snap[f] or {}).get('unit_nav') is None: b='provider_null'
    else: b='other'
    comp[(r['schedule_class'],b,shape(f,nm))]+=1
log('comp', json.dumps({'%s|%s|%s'%k:v for k,v in comp.items()}, ensure_ascii=False, indent=0))

# second HTTP sample: provider_null_no_prev + 3 not_listed with history
def api(code):
    url='https://api.fund.eastmoney.com/f10/lsjz?fundCode=%s&pageIndex=1&pageSize=8'%code
    req=urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36','Referer':'https://fundf10.eastmoney.com/','Accept':'application/json'})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read().decode('utf-8','replace'))

noprev=[r for r in gap if str(r['fcode']) in snap and (snap[str(r['fcode'])] or {}).get('unit_nav') is None and (snap[str(r['fcode'])] or {}).get('prev_unit_nav') is None]
noprev=sorted(noprev,key=lambda r:str(r['fcode']))
pick=[noprev[int(i*len(noprev)/5.0)] for i in range(5)]
nl=[r for r in gap if str(r['fcode']) not in snap and has_hist(str(r['fcode']))>0 and shape(str(r['fcode']),(conn.execute("SELECT name FROM fund WHERE fcode=?",(str(r['fcode']),)).fetchone() or {'name':None})['name'])=='other']
nl=sorted(nl,key=lambda r:str(r['fcode']))
pick += [nl[int(i*len(nl)/3.0)] for i in range(3)]
out=[]
for r in pick:
    f=str(r['fcode']); nm=conn.execute("SELECT name FROM fund WHERE fcode=?",(f,)).fetchone()
    rec={'code':f,'name':nm['name'] if nm else None,'cls':r['schedule_class'],
         'in_snap':f in snap,'snap_unit':(snap.get(f) or {}).get('unit_nav'),'snap_prev':(snap.get(f) or {}).get('prev_unit_nav'),
         'db_last_nav':r['last_nav_date'],'nav_td_since':r['nav_td_since']}
    try:
        d=api(f); lst=(d.get('Data') or {}).get('LSJZList') or []
        rec['api_top']=lst[0].get('FSRQ') if lst else None
        rec['api_top_unit']=lst[0].get('DWJZ') if lst else None
        rec['api_dates']=[x.get('FSRQ') for x in lst[:4]]
    except Exception as e:
        rec['api_err']=type(e).__name__+':'+str(e)[:60]
    rec['verdict']='now_disclosed' if rec.get('api_top')==BD else ('no_disclosure' if rec.get('api_top') and rec['api_top']<BD else 'unknown')
    out.append(rec); log('x',f,rec.get('api_top'),rec['verdict'])
    time.sleep(2.0)
print(json.dumps({'extra_samples':out}, ensure_ascii=False))
