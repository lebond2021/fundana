
import sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)
for t in ('fund','fund_meta','fund_fee_meta','fund_holding_bond','fund_lifecycle_state'):
    try:
        cols=[r[1] for r in c.execute(f"PRAGMA table_info({t})")]
        print(t,'->',cols[:24])
    except Exception as e: print(t,'ERR',e)
