
import sqlite3, json, os
bases=[r'C:/Users/nick/Documents/fund/fund/backups/20261211T074346-daily/fundana.db',
       r'C:/Users/nick/Documents/fund/fund/backups/20261210T213359-daily/fundana.db',
       r'C:/Users/nick/Documents/fund/fund/backups/20261210T220640-pre-1.0.11/fundana.db',
       r'C:/Users/nick/Documents/fund/fund/backups/20261210T080503-daily/fundana.db']
for p in bases:
    print('===',os.path.basename(os.path.dirname(p)), os.path.getsize(p)/1e9,'GB')
    try:
        c=sqlite3.connect('file:'+p+'?mode=ro',uri=True); c.row_factory=sqlite3.Row
        print(' Q3 rows',c.execute("SELECT count(*) FROM fund_holding_bond WHERE report_period='2026Q3'").fetchone()[0])
        print(' Q3 funds',c.execute("SELECT count(DISTINCT fcode) FROM fund_holding_bond WHERE report_period='2026Q3'").fetchone()[0])
        try:
            print(' migr',c.execute("SELECT count(*),max(version) FROM schema_migration").fetchone()[0:2])
        except Exception as e: print(' migr ERR',e)
        c.close()
    except Exception as e:
        print(' ERR',e)
