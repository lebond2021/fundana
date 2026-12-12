import json, sqlite3
from fundana import universe, config as cfg_mod
cfg = cfg_mod.load() if hasattr(cfg_mod, 'load') else cfg_mod.load_config()
p = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); p.row_factory = sqlite3.Row
rep = universe.coverage_report(p, cfg, '2026-12-11')
print('top keys', list(rep))
for k, v in rep.items():
    if isinstance(v, list):
        print('list key', k, 'len', len(v), 'sample', json.dumps(v[0], ensure_ascii=False, default=str)[:600])
    elif isinstance(v, dict):
        print('dict key', k, 'keys', list(v)[:12])
