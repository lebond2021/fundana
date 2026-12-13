
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
print('== publication latest 12 ==')
for r in c.execute("select publication_id, run_id, generation, created_at, status, nav_as_of, metric_as_of, context_id, coverage_as_of, coverage_evidence_id, coverage_pct, coverage_qualified, coverage_basis, supersedes_publication_id from publication order by generation desc, created_at desc limit 12"):
    print(dict(r))
print()
print('== coverage projection ==')
for r in c.execute("select * from screen_run_coverage_projection"):
    print(dict(r))
print()
print('== screen_run latest 8 ==')
for r in c.execute("select run_id, profile, universe_count, base_pass_count, formal_count, locked_count, published_count, business_date, nav_as_of, context_id, coverage_pct, coverage_evidence_id, coverage_as_of from screen_run order by created_at desc limit 8"):
    print(dict(r))
