
import json, sqlite3, datetime
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
out = {}
cols = [r[1] for r in c.execute("PRAGMA table_info(screen_run)")]
out['screen_run_cols'] = cols
sel = [x for x in ['run_id','id','business_date','nav_as_of','coverage_pct','coverage_as_of','status','started_at','finished_at'] if x in cols]
rows = c.execute("select %s from screen_run order by rowid desc limit 4" % ','.join(sel)).fetchall()
out['screen_runs'] = [dict(r) for r in rows]
out['mig_count'] = c.execute("select count(*) from schema_migration").fetchone()[0]
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))
