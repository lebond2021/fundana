
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
for t in ('fund_lifecycle_state','fund_lifecycle','universe_scope_v2','fund','fund_holding','fund_fee_tier','fund_fee_schedule','fund_fee_meta','forward_observation','forward_cohort','forward_member','src_rank_row','screen_pick','screening_snapshot'):
    print('==',t,[x[1]+':'+x[2] for x in c.execute(f"PRAGMA table_info({t})")])
print()
print('fls states:', [tuple(r) for r in c.execute("SELECT lifecycle_state,count(*) FROM fund_lifecycle_state GROUP BY 1 ORDER BY 2 DESC")])
print('fls rows:', c.execute("SELECT count(*) FROM fund_lifecycle_state").fetchone()[0])
print('scope pool/state:', [tuple(r) for r in c.execute("SELECT pool,lifecycle_state,disclosure_expected,included,count(*) FROM universe_scope_v2 WHERE context_id='fa94fec445ca93e832e239f00a77bf48' GROUP BY 1,2,3,4 ORDER BY 5 DESC")])
print('nav on 12-10 distinct fcode:', c.execute("SELECT count(DISTINCT fcode) FROM fund_nav_daily WHERE nav_date='2026-12-10'").fetchone()[0])
print('nav on 12-10 bond type:', c.execute("SELECT count(DISTINCT n.fcode) FROM fund_nav_daily n JOIN fund f ON f.fcode=n.fcode WHERE n.nav_date='2026-12-10' AND f.type_code LIKE 'bond%'").fetchone()[0])
print('fund cols sample:', [dict(r) for r in c.execute("SELECT * FROM fund LIMIT 1")][0])
