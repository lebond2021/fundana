import sys, json, sqlite3
sys.path.insert(0,'/opt/src')
from pathlib import Path
import fundana.config as cfgmod
cfgmod.ROOT=Path('/app')
conn=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
q=lambda s,p=(): [tuple(r) for r in conn.execute(s,p).fetchall()]
print('screen_pick', q("SELECT run_id, COUNT(*) FROM screen_pick GROUP BY run_id ORDER BY run_id DESC LIMIT 3"))
print('accum_proxy n', q("SELECT COUNT(DISTINCT fcode) FROM fund_metric WHERE period_days=365 AND return_basis='accum_proxy'"))
print('boards', q("SELECT board, COUNT(*) FROM screen_pick WHERE run_id=(SELECT run_id FROM screen_pick ORDER BY created_at DESC LIMIT 1) GROUP BY board"))
print('latest run', q("SELECT run_id, created_at FROM screen_pick ORDER BY created_at DESC LIMIT 1"))
