
import sqlite3, json, sys
sys.path.insert(0, '/app')
from fundana import navcadence, coverage_policy as cp

CTX = '0b52fa3767a4f30ace88b1caea24aaae'
RUN = '20261212T225733-screen-d8fcf4'
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row

members = [dict(r) for r in c.execute(
    "select fcode, included, reason, pool, estab_date, first_nav_date, last_nav_date, nav_on_date, lifecycle_state, disclosure_expected"
    " from universe_scope_v2 where context_id=? order by fcode", (CTX,))]
codes = [m['fcode'] for m in members if m['included']]
print('scope_rows=%d included=%d' % (len(members), len(codes)), file=sys.stderr)

hist = navcadence.load_histories(c, codes, '2026-12-11', 180)
meta = navcadence.load_meta(c, codes)
ev = cp._evidence_map(c, '2026-12-11')
rows = []
for m in members:
    code = str(m['fcode'])
    rows.append(cp.build_row(m, meta.get(code) or {}, hist.get(code, []), '2026-12-11', ev,
                             grace_days=90, new_fund_days=30, overdue_window_days=30))
summary = cp.summarize(rows, '2026-12-11', '2026-12-11')

agg = {
    'full': [summary['full_universe_size'], summary['params']['covered_on_date']],
    'due': [summary['due_universe_size'], summary['verified_due_covered'], summary['unknown_or_unverified_due']],
    'by_class': {k: {kk: v[kk] for kk in ('n','due','due_covered','nav_on_date','no_series','not_due','unknown_or_unverified')} for k, v in summary['by_class'].items()},
    'evidence_mix': summary['params']['evidence_mix'],
    'strict_due_covered': summary['params']['strict_due_covered'],
    'excused': summary['params']['grace_excused'],
    'date_evidence': None,
    'rows': rows,
}
json.dump(agg, sys.stdout, ensure_ascii=False)
