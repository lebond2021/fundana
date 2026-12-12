import sys, json, sqlite3
sys.path.insert(0, '/opt/src')
from pathlib import Path
import fundana.config as cfgmod
cfgmod.ROOT = Path('/app')
from fundana import actiongap
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
codes = actiongap.candidate_codes(conn, limit=400)
gaps = actiongap.detect(conn, codes=codes, as_of='2026-12-11', lookback_days=60, limit=50)
from collections import Counter
print(json.dumps({
 'candidates': len(codes),
 'detected': len(gaps),
 'signals': dict(Counter(g['signal'] for g in gaps)),
 'funds': len({g['fcode'] for g in gaps}),
 'amount_unknown': sum(g['amount_unknown'] for g in gaps),
 'samples': [{k: g.get(k) for k in ('fcode','date','signal','raw_value','implied_amount','nav_change','acc_change')} for g in gaps[:12]],
}, ensure_ascii=False, indent=2))
