import sqlite3, json, sys
from pathlib import Path
sys.path.insert(0, '/opt/src')
import fundana.config as cfgmod
cfgmod.ROOT = Path('/app')
from fundana import universe, navcadence, coverage_policy
cfg = cfgmod.load_config()
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
def q(s, p=()):
    return [dict(r) for r in c.execute(s, p)]
def cs(s, p=()):
    return {str(r[0]) for r in c.execute(s, p)}
BD = '2026-12-11'
out = {}
out['cohort_pit_zero_nav'] = {}
for d in ['2026-12-10','2026-12-11']:
    out['cohort_pit_zero_nav'][d] = len(cs("SELECT f.fcode FROM fund f WHERE f.first_seen_date='2026-12-08' AND NOT EXISTS(SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode AND n.nav_date<=?)", (d,)))
out['first_seen_counts'] = q("SELECT first_seen_date, COUNT(*) n FROM fund WHERE first_seen_date >= '2026-11-20' GROUP BY 1 ORDER BY 1")
out['cohort1208_breakdown'] = q("SELECT CASE WHEN f.name LIKE '%T' THEN 'T' ELSE 'other' END k, CASE WHEN x.n=0 THEN 'zero' WHEN x.n<5 THEN '1to4' ELSE '5plus' END b, COUNT(*) n FROM fund f JOIN (SELECT fcode, COUNT(*) n FROM fund_nav_daily GROUP BY fcode) x ON x.fcode=f.fcode WHERE f.first_seen_date='2026-12-08' GROUP BY 1,2")
out['cohort1208_nonav_n'] = q("SELECT COUNT(*) n FROM fund f WHERE f.first_seen_date='2026-12-08' AND (SELECT COUNT(*) FROM fund_nav_daily d WHERE d.fcode=f.fcode) < 5")[0]['n']
pools = universe.build_pools(conn, cfg, BD, None)
members = pools['members']
codes = [str(m['fcode']) for m in members]
meta = navcadence.load_meta(conn, codes)
prev = {}
flip = {}
dates = ['2026-12-09','2026-12-10','2026-12-11','2027-01-01','2027-01-07','2027-01-08','2027-03-01']
summ = {}
for as_of in dates:
    hist = navcadence.load_histories(conn, codes, as_of, 180)
    ev = coverage_policy._evidence_map(conn, as_of)
    rows = [coverage_policy.build_row(m, meta.get(str(m['fcode'])) or {}, hist.get(str(m['fcode']), []), as_of, ev) for m in members]
    s = coverage_policy.summarize(rows, BD, as_of)
    summ[as_of] = {'due': s['due_universe_size'], 'covered': s['verified_due_covered'], 'due_pct': round(100.0*s['verified_due_covered']/s['due_universe_size'], 2) if s['due_universe_size'] else None, 'full_pct': round(100.0*sum(1 for r in rows if r['in_pool'] and r['nav_on_date'])/s['full_universe_size'], 2), 'full_n': s['full_universe_size'], 'blocked': s['blocked_by'], 'unknown_sched': s['unknown_schedule_count']}
    cur = {r['fcode']: r['due'] for r in rows}
    if prev:
        gained = [k for k,v in cur.items() if v and not prev.get(k)]
        lost = [k for k,v in cur.items() if not v and prev.get(k)]
        byseen = {}
        for k in gained:
            d = (meta.get(k) or {}).get('first_seen_date')
            byseen[str(d)] = byseen.get(str(d), 0) + 1
        flip[as_of] = {'gained': len(gained), 'lost': len(lost), 'gained_by_first_seen': byseen}
    prev = cur
out['summary'] = summ
out['due_flips'] = flip
s230 = cs("SELECT fcode FROM fund_lifecycle_state WHERE availability_state='NO_VENDOR_NAV_SERIES'")
h = navcadence.load_histories(conn, codes, '2026-12-11', 180)
ev = coverage_policy._evidence_map(conn, '2026-12-11')
rows = [coverage_policy.build_row(m, meta.get(str(m['fcode'])) or {}, h.get(str(m['fcode']), []), '2026-12-11', ev) for m in members]
s230due = [r for r in rows if r['fcode'] in s230 and r['due']]
out['s230_due_1211'] = {'n': len(s230due), 'classes': {k: sum(1 for r in s230due if r['schedule_class']==k) for k in set(r['schedule_class'] for r in s230due)}, 'basis': {k: sum(1 for r in s230due if r['due_basis']==k) for k in set(r['due_basis'] for r in s230due)}, 'sample': [r['fcode'] for r in s230due[:8]]}
print(json.dumps(out, ensure_ascii=False, default=str))