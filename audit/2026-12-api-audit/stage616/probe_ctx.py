
import json, sqlite3, sys, os
sys.path.insert(0, '/app')
from fundana import config as cfgmod
cfg = cfgmod.load_config()
db = os.environ.get('FUNDANA_DB') or '/app/var/db/fundana.db'
conn = sqlite3.connect('file:%s?mode=ro' % db, uri=True)
conn.row_factory = sqlite3.Row
out = {}
out['tables'] = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
out['schema'] = [dict(r) for r in conn.execute("SELECT * FROM schema_migration ORDER BY rowid DESC LIMIT 3")]
def rows(sql, args=()):
    try:
        return [dict(r) for r in conn.execute(sql, args)]
    except Exception as e:
        return [{'error': str(e)}]
out['publication_latest'] = rows("SELECT * FROM publication ORDER BY rowid DESC LIMIT 3")
out['run_context_cols'] = [r[1] for r in conn.execute("PRAGMA table_info(run_context)")]
out['screen_run_cols'] = [r[1] for r in conn.execute("PRAGMA table_info(screen_run)")]
out['screen_run_latest'] = rows("SELECT * FROM screen_run ORDER BY rowid DESC LIMIT 2")
out['coverage_evidence_cols'] = [r[1] for r in conn.execute("PRAGMA table_info(coverage_evidence)")] if conn.execute("SELECT name FROM sqlite_master WHERE name='coverage_evidence'").fetchone() else []
out['coverage_evidence_latest'] = rows("SELECT * FROM coverage_evidence ORDER BY rowid DESC LIMIT 2")
out['fund_count'] = conn.execute("SELECT COUNT(*) FROM fund").fetchone()[0]
out['nav_max'] = conn.execute("SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()[0]
print(json.dumps(out, ensure_ascii=False, default=str)[:30000])
