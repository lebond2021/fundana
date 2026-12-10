
import sqlite3, os, pathlib
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory = sqlite3.Row
def q(sql, *a): return [dict(r) for r in c.execute(sql, a)]
print('== publication latest ==')
for r in q("select generation, publication_id, run_id, nav_as_of, metric_as_of, created_at, status from publication order by generation desc limit 3"): print(r)
print('== publication_attempt ==')
for r in q("select attempt_id, run_id, status, generation, revision_id, stage, started_at, finished_at from publication_attempt order by started_at desc limit 4"): print(r)
print('== screen_run latest ==')
for r in q("select run_id, business_date, nav_as_of, metric_as_of, universe_count, base_pass_count, formal_count, locked_count, published_count, status, created_at from screen_run order by created_at desc limit 3"): print(r)
print('== run_context ==')
for r in q("select business_date, run_id, screen_run_id, nav_as_of, metric_as_of, universe_size, covered_on_as_of, coverage_pct, substr(universe_hash,1,12) h, source, created_at from run_context order by business_date desc limit 5"): print(r)
print('run_context rows', q("select count(*) n from run_context")[0]['n'], '| universe_scope rows', q("select count(*) n from universe_scope")[0]['n'], '| dates', q("select count(distinct business_date) n from universe_scope")[0]['n'])
p = pathlib.Path('/app/reports/.publication_current')
print('== pointer ==', p.is_symlink(), os.readlink(p) if p.is_symlink() else None)
print('== daily runs since 12-07 ==')
for r in q("select run_id, status, started_at, finished_at, notes from run where mode='daily' and started_at >= '2026-12-07' order by started_at"): print(r)
rid = q("select run_id from run where mode='daily' order by started_at desc limit 1")[0]['run_id']
rows = q("select stage, status from run_stage where run_id=? order by seq", rid)
print('== stages', rid, len(rows), [r['stage'] for r in rows])
