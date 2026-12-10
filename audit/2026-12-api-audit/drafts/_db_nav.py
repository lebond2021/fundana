
import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
cols = [r[1] for r in c.execute("PRAGMA table_info(fund_nav_daily)")]
print(json.dumps({"cols": cols}, ensure_ascii=True))
codes = ["000001","000003","110022","511090","000198"]
q = "select fcode, count(*), min(nav_date), max(nav_date) from fund_nav_daily where fcode in (%s) group by fcode" % ",".join("?"*len(codes))
print(json.dumps(list(c.execute(q, codes)), ensure_ascii=True))
