import json, sqlite3, collections
from datetime import date
from fundana import config, coverage_policy, navcadence
cfg = config.load_config()
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
out = {}
for day in ['2026-12-04','2026-12-09','2026-12-11']:
    ev = coverage_policy.evaluate_day(conn, cfg, day, as_of='2026-12-09' if day>'2026-12-09' else day)
    out[day] = {k: ev.get(k) for k in ['full_universe_size','due_universe_size','verified_due_covered','exact_date_coverage','expected_disclosure_coverage','due_pass','full_pass','qualified','blocked_by']}
    out[day]['by_class'] = {k: {kk: v[kk] for kk in ('n','due','due_covered','not_due','nav_on_date')} for k, v in ev['by_class'].items()}
# lifecycle table
cols = [r[1] for r in conn.execute("pragma table_info(fund_lifecycle)")]
out['lifecycle_cols'] = cols
out['lifecycle'] = [dict(r) for r in conn.execute("select * from fund_lifecycle limit 5")]
out['lifecycle_counts'] = collections.Counter(
    (r[0], r[1]) for r in conn.execute("select lifecycle_state, count(*) from fund_lifecycle group by 1")
).most_common() if 'lifecycle_state' in cols else None
print(json.dumps(out, ensure_ascii=False, default=str)[:8000])
