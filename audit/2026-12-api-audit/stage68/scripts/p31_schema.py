
import sqlite3, json
from collections import Counter
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
print("fund_family cols:", [c[1] for c in q("PRAGMA table_info(fund_family)")])
print(q("SELECT * FROM fund_family LIMIT 2")[0].keys())
for x in q("SELECT * FROM fund_family LIMIT 2"): print({k:str(x[k])[:60] for k in x.keys()})
print("sample tenure:", [dict(x) for x in q("SELECT * FROM fund_manager_tenure LIMIT 3")])
print("sample scale:", [dict(x) for x in q("SELECT fcode,report_period,share_scale_billion FROM fund_scale_history WHERE fcode='000015' ORDER BY report_period DESC LIMIT 3")])
print("fund cols:", [c[1] for c in q("PRAGMA table_info(fund)")])
