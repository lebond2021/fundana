import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
r = c.execute("SELECT pools_json FROM run_context_v2 ORDER BY created_at DESC LIMIT 1").fetchone()
cp = json.loads(r['pools_json'])['coverage_policy']
for k in ('mode','full_universe_size','full_threshold','due_universe_size','due_threshold','verified_due_covered','due_pass','full_pass','legacy_coverage_pct','legacy_effective_date','qualified','blocked_by','overdue_disclosure_rate','exact_date_coverage','expected_disclosure_coverage','usable_nav_coverage','params'):
    print(k, '=', json.dumps(cp.get(k), ensure_ascii=False)[:300])