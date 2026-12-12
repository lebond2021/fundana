
import sqlite3, json, sys, gzip, collections
from pathlib import Path
sys.path.insert(0, '/app')
from fundana import config, universe, coverage_policy
from fundana.fetch import parsers

def log(*a): print(' '.join(str(x) for x in a), file=sys.stderr)
RID='20261211T213000-daily-4351d5'; BD='2026-12-11'; PREV='2026-12-10'; CID='9e1bf771e70f5d8d77fdee306db2986c'
conn=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); conn.row_factory=sqlite3.Row
cfg=config.load_config(Path('/app'))
pools=universe.build_pools(conn,cfg,BD,'bond')
rows=coverage_policy.classify_funds(conn,cfg,BD,BD,types='bond',pools=pools)
gap=[r for r in rows if r['due'] and not (r['nav_on_date'] and r['evidence_kind']!='unproven')]
gcodes=[str(r['fcode']) for r in gap]

# src_snapshot_status on BD
q=conn.execute("SELECT COUNT(*) n, SUM(CASE WHEN unit_nav IS NULL THEN 1 ELSE 0 END) nul FROM src_snapshot_status WHERE business_date=?",(BD,)).fetchone()
log('snapshot_status',BD,'rows',q['n'],'null_unit',q['nul'])
dates=[r[0] for r in conn.execute("SELECT DISTINCT business_date FROM src_snapshot_status ORDER BY business_date DESC LIMIT 8")]
log('snapshot_status dates', dates)

present=set(r[0] for r in conn.execute("SELECT code FROM src_snapshot_status WHERE business_date=?",(BD,)))
log('gap in snapshot_status', sum(1 for c in gcodes if c in present), 'of', len(gcodes))

# for not-present gap codes: last seen date in snapshot_status
miss=[c for c in gcodes if c not in present]
lastseen={}
for c in miss:
    r=conn.execute("SELECT MAX(business_date) d FROM src_snapshot_status WHERE code=?",(c,)).fetchone()
    lastseen[c]=r['d']
log('missing from status: last seen dist', collections.Counter(lastseen.values()).most_common(8))
# next_open_date evidence
no=[]
for c in miss[:400]:
    r=conn.execute("SELECT business_date,next_open_date,unit_nav,nav_date_md,flag_code FROM src_snapshot_status WHERE code=? ORDER BY business_date DESC LIMIT 1",(c,)).fetchone()
    if r: no.append({'code':c,'bd':r['business_date'],'next_open':r['next_open_date'],'unit':r['unit_nav'],'nav_md':r['nav_date_md'],'flag':r['flag_code']})
log('next_open sample', json.dumps(no[:15], ensure_ascii=False))
log('next_open nonnull', sum(1 for x in no if x['next_open']), 'of', len(no))

# universe_scope_v2 for our context
q2=conn.execute("SELECT COUNT(*) n, SUM(included) inc, SUM(nav_on_date) nod, SUM(disclosure_expected) de FROM universe_scope_v2 WHERE context_id=?",(CID,)).fetchone()
log('scope_v2', dict(q2))
dist=collections.Counter((r['pool'],r['disclosure_expected'],r['reason']) for r in conn.execute("SELECT pool,disclosure_expected,reason FROM universe_scope_v2 WHERE context_id=?",(CID,)))
log('scope_v2 dist', dist.most_common(12))
