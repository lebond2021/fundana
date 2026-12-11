
import sqlite3, json
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
print("periods",[dict(r) for r in cur.execute("SELECT report_period,COUNT(*) n,COUNT(DISTINCT fcode) f FROM fund_holding_bond GROUP BY report_period ORDER BY report_period DESC LIMIT 8")])
print("scale tables",[r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%scale%'")])
print("scale cols",[c[1] for c in cur.execute("PRAGMA table_info(fund_scale_history)")])
print("scale periods",[dict(r) for r in cur.execute("SELECT report_period,COUNT(*) n FROM fund_scale_history GROUP BY report_period ORDER BY report_period DESC LIMIT 5")])
