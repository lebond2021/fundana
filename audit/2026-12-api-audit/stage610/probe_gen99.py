import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s,*a: c.execute(s,*a).fetchall()
out={}
out['runs']=[dict(x) for x in q("SELECT run_id, mode, status, started_at, finished_at, notes FROM run ORDER BY started_at DESC LIMIT 4")]
out['pubs']=[dict(x) for x in q("SELECT generation, publication_id, nav_as_of, created_at, run_id FROM publication ORDER BY generation DESC LIMIT 3")]
out['fuse_events']=[dict(x) for x in q("SELECT source, as_of, codes, inserted, skipped_existing, conflicts, dry_run, at FROM fusion_event ORDER BY rowid DESC LIMIT 2")]
print(json.dumps(out, ensure_ascii=False, default=str, indent=1)[:3500])