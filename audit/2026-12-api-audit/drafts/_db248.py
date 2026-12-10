
import sqlite3, json, os
codes = json.load(open("/app/audit_codes_248.json"))
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
q = "select fcode,type_text,fund_status,identity_status from fund where fcode in (%s)" % ",".join("?"*len(codes))
rows = list(c.execute(q, codes))
print(json.dumps(rows, ensure_ascii=True))
