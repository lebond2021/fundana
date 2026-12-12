import sys, json
sys.path.insert(0,'/opt/src')
from pathlib import Path
import fundana.config as cfgmod
cfgmod.ROOT = Path('/app')
import sqlite3
from fundana import coverage_policy, config
cfg = config.load_config()
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
out = {}
for d in ('2026-12-11','2027-01-08'):
    r = coverage_policy.evaluate_date(conn, cfg, d)
    dr = r.get('due_risk') or {}
    out[d] = {'keys': sorted(r.keys())[:20],
              'due': r.get('due'), 'due_covered': r.get('due_covered'),
              'due_pct': r.get('due_pct') or r.get('due_coverage_pct'),
              'counts': dr.get('counts')}
print(json.dumps(out, ensure_ascii=False, indent=2, default=str)[:2500])
