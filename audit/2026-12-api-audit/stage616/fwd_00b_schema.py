
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
tabs=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
print(json.dumps(tabs, ensure_ascii=False))
for t in ['fund_lifecycle_state','fund_lifecycle','fund_buyable_daily','publication','fund']:
    if t in tabs:
        print('\n==',t)
        print(c.execute("SELECT sql FROM sqlite_master WHERE name=?",(t,)).fetchone()[0][:1200])
