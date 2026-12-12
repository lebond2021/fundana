
import sqlite3, json, sys, gzip, time, urllib.request, collections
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
raw=gzip.decompress(conn.execute("SELECT bytes_gz FROM raw_object WHERE sha256=?",(snap_sha,)).fetchone()[0]).decode('utf-8','replace')
snap={r['code']:r for r in parsers.parse_nav_snapshot(raw)['rows']}
canon={str(r['fcode']):r['unit_nav'] for r in conn.execute("SELECT fcode,unit_nav FROM fund_nav_daily WHERE nav_date=?",(PREV,))}

def bucket(r):
    f=str(r['fcode'])
    if r['nav_on_date'] and r['evidence_kind']=='unproven': return 'row_unproven'
    if f not in snap: return 'not_listed'
    s=snap[f]
    if s.get('unit_nav') is None:
        return 'provider_null_with_prev' if s.get('prev_unit_nav') is not None else 'provider_null_no_prev'
    return 'other'

buckets=collections.defaultdict(list)
for r in gap: buckets[bucket(r)].append(r)
log('buckets', {k:len(v) for k,v in buckets.items()})

def pick(rs, n):
    rs=sorted(rs, key=lambda r: str(r['fcode']))
    if len(rs)<=n: return rs
    step=len(rs)/float(n)
    return [rs[int(i*step)] for i in range(n)]

sel=[]
sel += [(r,'provider_null') for r in pick(buckets['provider_null_with_prev'],6)]
sel += [(r,'not_listed_daily') for r in pick([x for x in buckets['not_listed'] if x['schedule_class']=='daily'],4)]
sel += [(r,'not_listed_weekly') for r in pick([x for x in buckets['not_listed'] if x['schedule_class']=='weekly'],2)]
sel += [(r,'row_unproven') for r in pick(buckets['row_unproven'],4)]
sel += [(r,'unknown_null') for r in pick([x for x in buckets['provider_null_with_prev'] if x['schedule_class']=='unknown_schedule'],2)]
log('sample', len(sel))

def api(code):
    url='https://api.fund.eastmoney.com/f10/lsjz?fundCode=%s&pageIndex=1&pageSize=8'%code
    req=urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36','Referer':'https://fundf10.eastmoney.com/','Accept':'application/json'})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read().decode('utf-8','replace'))

out=[]
for i,(r,tag) in enumerate(sel):
    f=str(r['fcode'])
    nm=conn.execute("SELECT name FROM fund WHERE fcode=?",(f,)).fetchone()
    rec={'code':f,'name':nm['name'] if nm else None,'tag':tag,'cls':r['schedule_class'],
         'db_last_nav':r['last_nav_date'],'nav_td_since':r['nav_td_since'],
         'snap_unit':(snap.get(f) or {}).get('unit_nav'),'snap_prev':(snap.get(f) or {}).get('prev_unit_nav'),
         'canon_prev_day':canon.get(f)}
    try:
        d=api(f)
        lst=(d.get('Data') or {}).get('LSJZList') or []
        rec['api_dates']=[x.get('FSRQ') for x in lst[:5]]
        rec['api_units']=[x.get('DWJZ') for x in lst[:5]]
        rec['api_top']=lst[0].get('FSRQ') if lst else None
        rec['api_top_unit']=lst[0].get('DWJZ') if lst else None
        rec['api_err']=None
    except Exception as e:
        rec['api_err']=type(e).__name__+':'+str(e)[:80]
    if rec.get('api_top')==BD:
        rec['verdict']='主源现已披露当日净值 -> 21:30 快照时点滞后/采集时点问题'
    elif rec.get('api_top') and rec['api_top']<BD:
        rec['verdict']='主源最新净值日早于目标日 -> 当日确实无披露'
    else:
        rec['verdict']='unknown(接口无数据)'
    out.append(rec)
    log(i,f,rec.get('api_top'),rec['verdict'][:24])
    time.sleep(2.0)
print(json.dumps({'sampled_at':conn.execute("SELECT datetime('now','localtime')").fetchone()[0],'n':len(out),'samples':out}, ensure_ascii=False))
