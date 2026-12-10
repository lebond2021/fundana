import json, sqlite3
from pathlib import Path
db = Path('/app/var/db/fundana.db')
conn = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
def cols(t):
    return [r[1] for r in c.execute(f"pragma table_info({t})")]
out = {}
out['cols'] = {t: cols(t) for t in ['publication','run','screen_batch','screen_threshold_meta','fund_metric','fund','fund_nav_daily']}
out['migrations'] = [r[0] for r in c.execute("select version from schema_migration order by version")][-10:]
out['pub'] = dict(c.execute("select * from publication order by generation desc limit 1").fetchone())
print(json.dumps(out, ensure_ascii=False, default=str)[:8000])
