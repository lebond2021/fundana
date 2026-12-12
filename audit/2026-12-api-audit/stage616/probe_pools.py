
import json, sqlite3, sys
sys.path.insert(0,'/app')
from fundana import config as cfgmod, universe
cfg = cfgmod.load_config()
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
types = cfg.get('universe','types') or None
out={}
for d in ('2026-12-11','2026-12-12','2026-12-10'):
    try:
        p = universe.build_pools(conn, cfg, d, types)
        out[d] = {'size': p['should_disclose_size'], 'screening': p['screening_size'],
                  'unknown': p['unknown_lifecycle'], 'hash': p['should_disclose_hash'],
                  'by_reason': p['by_reason'], 'by_pool': p['by_pool'], 'monitor': p['monitor_size'],
                  'included_n': len(p['included'])}
        rep = universe.coverage_report(conn, cfg, d, types)
        out[d]['coverage'] = {k: rep['should_disclose'].get(k) for k in ('size','covered','coverage_pct','effective_date')}
        out[d]['policy_full'] = (rep.get('coverage_policy') or {}).get('full_universe_size')
    except Exception as e:
        out[d] = {'error': repr(e)}
print(json.dumps(out, ensure_ascii=False, default=str)[:8000])
