
import sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
print("src cols", [r[1] for r in c.execute("PRAGMA table_info(src_zqcc_holding)")])
print("canonical cols", [r[1] for r in c.execute("PRAGMA table_info(fund_holding_bond)")])
print("periods", [dict(r) for r in c.execute("SELECT report_period, COUNT(*) n FROM fund_holding_bond GROUP BY 1 ORDER BY 1 DESC LIMIT 6")])
