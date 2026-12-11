import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); c.row_factory = sqlite3.Row
for t in ('screen_pick','fund_buyable_daily','fund_metric','screen_threshold'):
    print(t, [r[1] for r in c.execute("PRAGMA table_info(%s)" % t)])
print('screen_pick sample', [dict(r) for r in c.execute("SELECT * FROM screen_pick LIMIT 2")])
print('buyable sample', [dict(r) for r in c.execute("SELECT * FROM fund_buyable_daily ORDER BY rowid DESC LIMIT 3")])
print('metric sample', [dict(r) for r in c.execute("SELECT * FROM fund_metric WHERE period_days=365 LIMIT 1")])
