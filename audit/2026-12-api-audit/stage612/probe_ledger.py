
import json, sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
out = {}
try:
    rows = c.execute("select * from recovery_point order by created_at").fetchall()
    out['recovery_point'] = [dict(r) for r in rows]
except Exception as e:
    out['recovery_point_err'] = str(e)
try:
    out['migrations_tail'] = [dict(r) for r in c.execute("select * from schema_migration order by rowid desc limit 3")]
except Exception as e:
    out['mig_err'] = str(e)
try:
    out['screen_runs'] = [dict(r) for r in c.execute("select id, business_date, nav_as_of, coverage_pct, coverage_as_of, status, started_at, finished_at from screen_run order by started_at desc limit 4")]
except Exception as e:
    out['sr_err'] = str(e)
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))
