import sqlite3
con=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); con.row_factory=sqlite3.Row; cur=con.cursor()
for c in ('030411','008646','030737','016003'):
    print('==',c, cur.execute("SELECT name FROM fund WHERE fcode=?",(c,)).fetchone()['name'])
    for r in cur.execute("SELECT nav_date,unit_nav,growth_pct FROM fund_nav_daily WHERE fcode=? ORDER BY nav_date",(c,)):
        print('  ',r['nav_date'],r['unit_nav'],r['growth_pct'])
