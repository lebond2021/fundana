
import sqlite3, json
codes = ["000107","000108","000109","000159","000160","000161","000581","000582","000583","000139","000140","000141","000159"]
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
q = "select fcode,name,fund_status from fund where fcode in (%s)" % ",".join("?"*len(codes))
print(json.dumps(list(c.execute(q, codes)), ensure_ascii=True))
