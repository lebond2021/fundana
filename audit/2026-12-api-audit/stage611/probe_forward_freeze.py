
import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
for r in c.execute("SELECT cohort_id, business_date, LENGTH(freeze_json) n, freeze_json FROM forward_cohort ORDER BY business_date DESC LIMIT 3"):
    print(r["cohort_id"], r["business_date"], r["n"])
    print(r["freeze_json"][:1200])
    print("---")
