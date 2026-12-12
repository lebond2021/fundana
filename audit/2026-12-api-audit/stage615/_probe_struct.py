
import sqlite3, json, sys, gzip, collections, re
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

def status(f):
    return conn.execute("SELECT business_date,next_open_date,flag_code,unit_nav,nav_date_md FROM src_snapshot_status WHERE code=? AND business_date<=? ORDER BY business_date DESC LIMIT 1",(f,BD)).fetchone()
def name(f):
    r=conn.execute("SELECT name FROM fund WHERE fcode=?",(f,)).fetchone(); return r['name'] if r else None
def lastnav(f):
    r=conn.execute("SELECT nav_date FROM fund_nav_daily WHERE fcode=? AND nav_date<=? ORDER BY nav_date DESC LIMIT 1",(f,BD)).fetchone()
    return r['nav_date'] if r else None

det=[]
for r in gap:
    f=str(r['fcode']); st=status(f)
    det.append({'code':f,'cls':r['schedule_class'],'name':name(f),
                'next_open_date':st['next_open_date'] if st else None,
                'flag_code':st['flag_code'] if st else None,
                'status_bd':st['business_date'] if st else None,
                'last_nav':lastnav(f)})
log('n',len(det))
log('flag dist', collections.Counter(str(x['flag_code']) for x in det).most_common())
log('nextopen future', sum(1 for x in det if x['next_open_date'] and x['next_open_date']>BD))
log('nextopen by cls', collections.Counter((x['cls'], bool(x['next_open_date'] and x['next_open_date']>BD)) for x in det).most_common())
# 9 weekly not_due
wd=[{'code':r['fcode'],'cadence_weekday':r['cadence_weekday'],'reason':r['excluded_reason'],'name':name(str(r['fcode'])),'last_nav':r['last_nav_date']} for r in rows if r['in_pool'] and r['schedule_class']=='weekly' and not r['due']]
log('weekly_not_due', json.dumps(wd, ensure_ascii=False))
log('cadence wd dist all weekly', collections.Counter(r['cadence_weekday'] for r in rows if r['in_pool'] and r['schedule_class']=='weekly'))
# staleness of gap last_nav
log('last_nav dist daily', collections.Counter(x['last_nav'] for x in det if x['cls']=='daily').most_common(10))
print(json.dumps({'detail':det,'weekly_not_due':wd}, ensure_ascii=False))
