
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
print('== run_context_v2 all ==')
for r in c.execute("select context_id, run_id, screen_run_id, business_date, nav_as_of, universe_size, covered_on_as_of, coverage_pct, screening_size, monitor_size, unknown_lifecycle, pending_size, stale_size, status, created_at from run_context_v2 order by created_at"):
    print(dict(r))
print()
print('== screen_run_input counts per run (latest 5 runs) ==')
for r in c.execute("select run_id, count(*) n, sum(layer_reached>=0) from screen_run_input group by run_id order by run_id desc limit 5"):
    print(dict(r))
print()
print('== gen102 scope: pool x lifecycle x disclosure ==')
CTX='0b52fa3767a4f30ace88b1caea24aaae'
for r in c.execute("select pool, lifecycle_state, disclosure_expected, included, reason, count(*) n from universe_scope_v2 where context_id=? group by pool, lifecycle_state, disclosure_expected, included, reason order by pool, n desc", (CTX,)):
    print(dict(r))
