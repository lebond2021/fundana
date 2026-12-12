import sqlite3, json, sys
from pathlib import Path
sys.path.insert(0, '/opt/src')
import fundana.config as cfgmod
cfgmod.ROOT = Path('/app')
from fundana import db, universe, navcadence, coverage_policy
cfg = cfgmod.load_config()
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
def q(s, p=()):
    return [dict(r) for r in c.execute(s, p)]
def cs(s, p=()):
    return {str(r[0]) for r in c.execute(s, p)}
BD = '2026-12-11'
DATES = ['2026-12-11','2027-01-01','2027-01-07','2027-01-08','2027-02-28']
pools = universe.build_pools(conn, cfg, BD, None)
members = pools['members']
codes = [str(m['fcode']) for m in members]
meta = navcadence.load_meta(conn, codes)
fls_estab = {str(r['fcode']): r['estab_date'] for r in q("SELECT fcode, estab_date FROM fund_lifecycle_state WHERE estab_date IS NOT NULL AND estab_date<>''")}
cohort = cs("SELECT f.fcode FROM fund f WHERE f.first_seen_date='2026-12-08'")
S230 = cs("SELECT fcode FROM fund_lifecycle_state WHERE availability_state='NO_VENDOR_NAV_SERIES'")
S72 = cs("SELECT fcode FROM fund_lifecycle_state WHERE availability_state='NOT_CHECKED'")
S24 = cs("SELECT fcode FROM fund_lifecycle_state WHERE lifecycle_state='NOT_EFFECTIVE'")
out = {'business_date': BD, 'members': len(members), 'included': sum(1 for m in members if m.get('included')), 'pool_keys': sorted(pools.keys()), 'per_date': {}}
for as_of in DATES:
    hist = navcadence.load_histories(conn, codes, as_of, 180)
    ev = coverage_policy._evidence_map(conn, as_of)
    rows = [coverage_policy.build_row(m, meta.get(str(m['fcode'])) or {}, hist.get(str(m['fcode']), []), as_of, ev) for m in members]
    s = coverage_policy.summarize(rows, BD, as_of)
    by = {}
    for r in rows:
        k = r['schedule_class'] + '/' + (r['schedule_reason'] or '-')
        by[k] = by.get(k, 0) + 1
    coh = [r for r in rows if r['fcode'] in cohort]
    coh_by = {}
    for r in coh:
        k = r['schedule_class'] + '/' + (r['schedule_reason'] or '-')
        coh_by[k] = coh_by.get(k, 0) + 1
    def stat(S):
        rs = [r for r in rows if r['fcode'] in S]
        return {'n': len(rs), 'in_pool': sum(1 for r in rs if r['in_pool']), 'due': sum(1 for r in rs if r['due']), 'pending': sum(1 for r in rs if r['schedule_class']=='LIFECYCLE_PENDING'), 'unknown_sched': sum(1 for r in rs if r['schedule_class']=='UNKNOWN_SCHEDULE'), 'excluded': {}}
    st = {'S230': stat(S230), 'S72': stat(S72), 'S24': stat(S24), 'cohort': stat(cohort)}
    for k in st:
        for r in rows:
            if r['fcode'] in ({'S230':S230,'S72':S72,'S24':S24,'cohort':cohort}[k]) and not r['due']:
                key = str(r['excluded_reason'] or 'not_due')
                st[k]['excluded'][key] = st[k]['excluded'].get(key, 0) + 1
    out['per_date'][as_of] = {'due_universe_size': s['due_universe_size'], 'full_universe_size': s['full_universe_size'], 'verified_due_covered': s['verified_due_covered'], 'unknown_or_unverified_due': s['unknown_or_unverified_due'], 'due_pass': s['due_pass'], 'full_pass': s['full_pass'], 'qualified': s['qualified'], 'blocked_by': s['blocked_by'], 'unknown_schedule_count': s['unknown_schedule_count'], 'class_reason': by, 'cohort_class_reason': coh_by, 'sets': st}
cf = {}
for as_of in DATES:
    hist = navcadence.load_histories(conn, codes, as_of, 180)
    due_n = 0; coh_due = 0; s230_due = 0
    for m in members:
        code = str(m['fcode'])
        if not m.get('included'):
            continue
        md = meta.get(code) or {}
        est = md.get('estab_date') or fls_estab.get(code)
        info = navcadence.classify(hist.get(code, []), as_of, active=(str(md.get('fund_status') or 'active')=='active'), estab=est, first_seen=md.get('first_seen_date'))
        cls = info['schedule_class']
        isdue = cls not in coverage_policy.NOT_DUE_CLASSES
        if isdue: due_n += 1
        if isdue and code in cohort: coh_due += 1
        if isdue and code in S230: s230_due += 1
    cf[as_of] = {'due_with_fls_estab': due_n, 'cohort_due': coh_due, 'S230_due': s230_due}
out['counterfactual_estab_from_fls'] = cf
print(json.dumps(out, ensure_ascii=False, default=str))