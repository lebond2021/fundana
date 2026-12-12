
import sqlite3, json, sys, gzip, collections
from pathlib import Path
sys.path.insert(0, '/app')
from fundana import config, universe, coverage_policy
from fundana.fetch import parsers

def log(*a): print(' '.join(str(x) for x in a), file=sys.stderr)
RID='20261211T213000-daily-4351d5'; BD='2026-12-11'; PREV='2026-12-10'
conn=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); conn.row_factory=sqlite3.Row
for t in ('fund_coverage','raw_evidence_gap','src_snapshot_status','universe_scope_v2'):
    cols=[r[1] for r in conn.execute("PRAGMA table_info(%s)"%t)]
    n=conn.execute("SELECT COUNT(*) FROM %s"%t).fetchone()[0]
    log(t, n, cols)

cfg=config.load_config(Path('/app'))
pools=universe.build_pools(conn,cfg,BD,'bond')
rows=coverage_policy.classify_funds(conn,cfg,BD,BD,types='bond',pools=pools)
gap=[r for r in rows if r['due'] and not (r['nav_on_date'] and r['evidence_kind']!='unproven')]
snap_sha=conn.execute("SELECT raw_sha256 FROM fetch_log WHERE run_id=? AND source_id='em_nav_snapshot'",(RID,)).fetchone()[0]
raw=gzip.decompress(conn.execute("SELECT bytes_gz FROM raw_object WHERE sha256=?",(snap_sha,)).fetchone()[0]).decode('utf-8','replace')
snap={r['code']:r for r in parsers.parse_nav_snapshot(raw)['rows']}

# phantom (后端) sibling test
zero=[str(r['fcode']) for r in gap if str(r['fcode']) not in snap and conn.execute("SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=?",(str(r['fcode']),)).fetchone()[0]==0]
res=[]
for f in zero:
    nm=conn.execute("SELECT name FROM fund WHERE fcode=?",(f,)).fetchone()['name']
    base=nm.split('(')[0]
    sib=conn.execute("SELECT fcode,name FROM fund WHERE name LIKE ? AND fcode<>? ORDER BY fcode",(base+'%',f)).fetchall()
    ok=[]
    for s in sib:
        c=conn.execute("SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=?",(s['fcode'],)).fetchone()[0]
        ok.append({'code':s['fcode'],'name':s['name'],'n_nav':c,'in_snap':s['fcode'] in snap})
    res.append({'code':f,'name':nm,'siblings':ok[:4]})
log('zero-hist',len(zero))
log('phantom', json.dumps(res[:20], ensure_ascii=False))
log('phantom summary', collections.Counter(('后端' in (x['name'] or '')) for x in res))
log('sib_with_nav', sum(1 for x in res if any(s['n_nav']>0 for s in x['siblings'])), 'of', len(res))
