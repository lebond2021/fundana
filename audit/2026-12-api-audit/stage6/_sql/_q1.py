
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
sql = """SELECT fcode, name, type_text, estab_date, fund_status FROM fund WHERE fcode IN ('213907') OR name LIKE '%(后端)%' OR name LIKE '%后端%' LIMIT 20"""
rows = [dict(r) for r in cur.execute(sql)]
print(json.dumps(rows, ensure_ascii=False, indent=1))
print("COUNT", len(rows))
