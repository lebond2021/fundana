
import sqlite3, json, sys, gzip, collections, datetime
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
log('gaps',len(gap))

snap_sha=conn.execute("SELECT raw_sha256 FROM fetch_log WHERE run_id=? AND source_id='em_nav_snapshot'",(RID,)).fetchone()[0]
raw=gzip.decompress(conn.execute("SELECT bytes_gz FROM raw_object WHERE sha256=?",(snap_sha,)).fetchone()[0]).decode('utf-8','replace')
parsed=parsers.parse_nav_snapshot(raw)
snap={r['code']:r for r in parsed['rows']}
canon={}
for r in conn.execute("SELECT fcode,unit_nav FROM fund_nav_daily WHERE nav_date=?",(PREV,)):
    canon[str(r['fcode'])]=r['unit_nav']
log('raw chars',len(raw),'snap',len(snap))

def raw_has(code): return ('"'+code+'"') in raw

# ---- A: not listed in snapshot ----
notlisted=[r for r in gap if str(r['fcode']) not in snap]
A=[]
for r in notlisted:
    f=str(r['fcode'])
    tot=conn.execute("SELECT COUNT(*) c, MIN(nav_date) a, MAX(nav_date) b FROM fund_nav_daily WHERE fcode=?",(f,)).fetchone()
    m=conn.execute("SELECT name,fund_status,estab_date FROM fund WHERE fcode=?",(f,)).fetchone()
    A.append({'code':f,'cls':r['schedule_class'],'raw_contains_code':raw_has(f),
              'nav_rows_total':tot['c'],'first_nav':tot['a'],'last_nav':tot['b'],
              'name':m['name'],'fund_status':m['fund_status'],'estab':m['estab_date'],
              'obs':r['obs'],'last_nav_date':r['last_nav_date']})
cnt=collections.Counter((x['raw_contains_code'], x['nav_rows_total']==0) for x in A)
log('A notlisted',len(A),dict(cnt))

# ---- B: provider null ----
B=[]
for r in gap:
    f=str(r['fcode'])
    if f not in snap: continue
    s=snap[f]
    if s.get('unit_nav') is not None: continue
    B.append({'code':f,'cls':r['schedule_class'],'unit_nav':s.get('unit_nav'),'prev_unit_nav':s.get('prev_unit_nav'),
              'acc_nav':s.get('acc_nav'),'prev_acc_nav':s.get('prev_acc_nav'),'growth_pct':s.get('growth_pct'),
              'change_value':s.get('change_value'),'purchase':s.get('purchase_status'),'redemption':s.get('redemption_status'),
              'canon_prev':canon.get(f),'last_nav_date':r['last_nav_date']})
cntB=collections.Counter((x['prev_unit_nav'] is None, x['canon_prev'] is None) for x in B)
log('B null',len(B),'prevNone/canonNone',dict(cntB))
Bkeys=collections.Counter(k for x in B for k,v in x.items() if v is None and k in ('acc_nav','growth_pct','change_value','purchase','redemption'))
log('B nullfields',dict(Bkeys))
