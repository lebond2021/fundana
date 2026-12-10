import sqlite3
c=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); c.row_factory=sqlite3.Row
ctx=c.execute("SELECT context_id FROM run_context_v2 ORDER BY business_date DESC LIMIT 1").fetchone()[0]
for code in ["213907","028480","028481","029576","029577","000003"]:
    r=c.execute("SELECT pool,reason,included,estab_date,last_nav_date,nav_on_date FROM universe_scope_v2 WHERE context_id=? AND fcode=?",(ctx,code)).fetchone()
    n=c.execute("SELECT COUNT(*),MIN(nav_date),MAX(nav_date) FROM fund_nav_daily WHERE fcode=?",(code,)).fetchone()
    print(code, dict(r) if r else None, "navrows",n[0],n[1],n[2])
print("should_disclose_total", c.execute("SELECT COUNT(*) FROM universe_scope_v2 WHERE context_id=? AND pool='should_disclose'",(ctx,)).fetchone()[0])
