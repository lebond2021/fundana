import json, sqlite3
from pathlib import Path
db = Path('/app/var/db/fundana.db')
conn = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
out = {}
for t in ['fund','fund_metric_daily','screen_decision','screen_pick','run','publication','fund_metric_comparability','fund_lifecycle','fund_nav_daily','screen_threshold_meta','fund_metric_invalid']:
    try:
        cols = [r['name'] for r in conn.execute(f'PRAGMA table_info({t})')]
        n = conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
        out[t] = {'n': n, 'cols': cols}
    except Exception as e:
        out[t] = {'error': str(e)}
print(json.dumps(out, ensure_ascii=False, indent=1))
