
import sqlite3, json, sys, gzip, collections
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

def navrows(f):
    return conn.execute("SELECT nav_date,unit_nav,date_evidence,nav_source FROM fund_nav_daily WHERE fcode=? ORDER BY nav_date",(f,)).fetchall()
def meta(f):
    r=conn.execute("SELECT name,fund_status,estab_date,first_seen_date,type_text FROM fund WHERE fcode=?",(f,)).fetchone()
    return dict(r) if r else {}

# names of not-listed
NL=[r for r in gap if str(r['fcode']) not in snap]
nl_summary=[]
for r in NL:
    f=str(r['fcode']); m=meta(f); nr=navrows(f)
    nl_summary.append({'code':f,'cls':r['schedule_class'],'name':m.get('name'),'status':m.get('fund_status'),
                       'estab':m.get('estab_date'),'n_nav':len(nr),'first':nr[0]['nav_date'] if nr else None,
                       'last':nr[-1]['nav_date'] if nr else None})
byc=collections.Counter((x['cls'], x['n_nav']==0, x['status']) for x in nl_summary)
log('NL by class/zero/status', dict(byc))
log('NL sample zero-history', json.dumps([x for x in nl_summary if x['n_nav']==0][:12], ensure_ascii=False))
log('NL sample with-history', json.dumps([x for x in nl_summary if x['n_nav']>0][:12], ensure_ascii=False))

# weekly 23: weekday distribution of last 10 nav dates
wk=[r for r in gap if r['schedule_class']=='weekly']
W=[]
for r in wk:
    f=str(r['fcode']); nr=navrows(f); last10=[x['nav_date'] for x in nr[-10:]]
    wd=collections.Counter(datetime_wd for datetime_wd in [])
    import datetime as _dt
    c=collections.Counter(_dt.date.fromisoformat(d).weekday() for d in last10)
    W.append({'code':f,'cadence_weekday':r['cadence_weekday'],'obs':r['obs'],'median_gap_td':r['median_gap_td'],
              'share_4_7_td':r['share_4_7_td'],'cadence_strength':r['cadence_strength'],
              'last_nav':r['last_nav_date'],'nav_td_since':r['nav_td_since'],
              'last10_weekdays':dict(sorted(c.items())),'last10':last10,
              'in_snap':f in snap,'snap_unit':(snap.get(f) or {}).get('unit_nav'),
              'snap_prev':(snap.get(f) or {}).get('prev_unit_nav')})
log('weekly23', json.dumps(W, ensure_ascii=False))

# has_row_unproven 43
U=[]
for r in gap:
    if r['nav_on_date'] and r['evidence_kind']=='unproven':
        f=str(r['fcode'])
        e=conn.execute("SELECT date_evidence,nav_source,unit_nav,growth_pct FROM fund_nav_daily WHERE fcode=? AND nav_date=?",(f,BD)).fetchone()
        p=conn.execute("SELECT unit_nav FROM fund_nav_daily WHERE fcode=? AND nav_date=?",(f,PREV)).fetchone()
        U.append({'code':f,'cls':r['schedule_class'],'date_evidence':e['date_evidence'],'src':e['nav_source'],
                  'unit':e['unit_nav'],'prev_unit':p['unit_nav'] if p else None,'growth':e['growth_pct'],
                  'obs':r['obs']})
log('unproven',len(U),dict(collections.Counter((x['cls'],x['date_evidence']) for x in U)))
log('unproven same_as_prev', sum(1 for x in U if x['prev_unit'] is not None and x['unit']==x['prev_unit']), 'of', len(U))

# tables mentioning disclosure / contract
tabs=[r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
log('tables_disclos', [t for t in tabs if 'disclos' in t or 'contract' in t or 'cadence' in t or 'rule' in t])
log('all_tables', len(tabs), tabs)
