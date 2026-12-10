
import sqlite3, json
from collections import Counter
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
print("share_class cols:", [c[1] for c in q("PRAGMA table_info(fund_share_class)")])
print([dict(x) for x in q("SELECT * FROM fund_share_class LIMIT 2")])
