import sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
print([r[1] for r in conn.execute("PRAGMA table_info(fund_scale_history)")])
for r in conn.execute("SELECT * FROM fund_scale_history WHERE fcode='003155' ORDER BY report_period DESC LIMIT 5"):
    print(dict(r))
print("-- NAV --")
for r in conn.execute("SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily WHERE fcode='003155' ORDER BY nav_date DESC LIMIT 4"):
    print(dict(r))
