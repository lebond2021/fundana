
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
ctx = c.execute('SELECT context_id FROM publication ORDER BY generation DESC LIMIT 1').fetchone()[0]
for d in ('2026-12-10', '2026-12-09', '2026-12-04'):
    due = c.execute("SELECT COUNT(*) FROM universe_scope_v2 WHERE context_id=? AND disclosure_expected='yes'", (ctx,)).fetchone()[0]
    cov = c.execute("SELECT COUNT(*) FROM universe_scope_v2 u JOIN fund_nav_daily n ON n.fcode=u.fcode AND n.nav_date=?"
                    " WHERE u.context_id=? AND u.disclosure_expected='yes'", (d, ctx)).fetchone()[0]
    print(d, 'due', due, 'cov', cov, 'pct %.2f' % (100.0*cov/due))
# 压力：把 no-nav 基金按"应披露"纳入分母
base_due, base_cov = 8427, None
tot = c.execute("SELECT COUNT(*) FROM universe_scope_v2 WHERE context_id=?", (ctx,)).fetchone()[0]
print('universe', tot)
print('unknown_lifecycle', c.execute("SELECT COUNT(*) FROM universe_scope_v2 WHERE context_id=? AND lifecycle_state='unknown_lifecycle'", (ctx,)).fetchone()[0])
print('no_nav_u', c.execute("SELECT COUNT(*) FROM universe_scope_v2 u WHERE u.context_id=? AND NOT EXISTS"
                           " (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=u.fcode)", (ctx,)).fetchone()[0])
