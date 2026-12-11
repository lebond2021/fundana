
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
def q(s,args=()):
    try: return c.execute(s,args).fetchone()[0]
    except Exception as e: return 'ERR '+str(e)
print('nav rows 12-10', q("SELECT count(*) FROM fund_nav_daily WHERE nav_date='2026-12-10'"))
print('nav distinct 12-10', q("SELECT count(DISTINCT fcode) FROM fund_nav_daily WHERE nav_date='2026-12-10'"))
print('metric distinct 12-10', q("SELECT count(DISTINCT fcode) FROM fund_metric_daily WHERE trade_date='2026-12-10'"))
print('fls last_nav 12-10', q("SELECT count(*) FROM fund_lifecycle_state WHERE last_nav_date='2026-12-10'"))
print('fund table n', q("SELECT count(*) FROM fund"))
print('scope yes', q("SELECT count(*) FROM universe_scope_v2 WHERE context_id='fa94fec445ca93e832e239f00a77bf48' AND disclosure_expected='yes'"))
print('scope yes incl', q("SELECT count(*) FROM universe_scope_v2 WHERE context_id='fa94fec445ca93e832e239f00a77bf48' AND disclosure_expected='yes' AND included=1"))
print('scope total', q("SELECT count(*) FROM universe_scope_v2 WHERE context_id='fa94fec445ca93e832e239f00a77bf48'"))
print('scope nav_on_date=1', q("SELECT count(*) FROM universe_scope_v2 WHERE context_id='fa94fec445ca93e832e239f00a77bf48' AND nav_on_date=1"))
print('scope last_nav 12-10', q("SELECT count(*) FROM universe_scope_v2 WHERE context_id='fa94fec445ca93e832e239f00a77bf48' AND last_nav_date='2026-12-10'"))
# look for 8175 anywhere in numeric columns of run_context_v2/screen_run history
for t,col in (('run_context_v2','covered_on_as_of'),('screen_run','universe_count'),('screen_run','base_pass_count')):
    rows=[tuple(r) for r in c.execute(f"SELECT {col},count(*) FROM {t} GROUP BY 1 HAVING {col} BETWEEN 8000 AND 8400")]
    print(t,col,rows[:10])
print('metric cols',[x[1] for x in c.execute("PRAGMA table_info(fund_metric_daily)")])
