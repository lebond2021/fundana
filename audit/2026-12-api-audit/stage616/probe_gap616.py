import json, sqlite3
from fundana import universe, config as cfg_mod
cfg = cfg_mod.load() if hasattr(cfg_mod, 'load') else cfg_mod.load_config()
p = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); p.row_factory = sqlite3.Row
out = {}
for bd in ('2026-12-11', '2026-12-09', '2026-12-08'):
    rep = universe.coverage_report(p, cfg, bd)
    rows = rep.get('rows') or []
    due = [r for r in rows if r.get('in_pool') and r.get('due')]
    miss = [r for r in due if not r.get('nav_on_date') or r.get('evidence_kind') == 'unproven']
    by_class = {}
    for r in miss:
        k = '%s/%s' % (r.get('schedule_class'), r.get('evidence_kind'))
        by_class[k] = by_class.get(k, 0) + 1
    by_reason = {}
    for r in rows:
        if r.get('in_pool'):
            k = r.get('excluded_reason') or 'in_pool'
            by_reason[k] = by_reason.get(k, 0) + 1
    out[bd] = {'should_disclose_size': (rep.get('should_disclose') or {}).get('size'),
               'covered': (rep.get('should_disclose') or {}).get('covered'),
               'coverage_pct': (rep.get('should_disclose') or {}).get('coverage_pct'),
               'due_n': len(due), 'due_missing_n': len(miss),
               'due_missing_by_class': dict(sorted(by_class.items(), key=lambda x: -x[1])),
               'pool_by_reason': dict(sorted(by_reason.items(), key=lambda x: -x[1])),
               'missing_codes_sample': [r.get('fcode') for r in miss[:20]]}
print(json.dumps(out, ensure_ascii=False, indent=1))
