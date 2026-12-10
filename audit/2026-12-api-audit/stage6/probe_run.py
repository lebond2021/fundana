import sqlite3,json
c=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); c.row_factory=sqlite3.Row
row=c.execute("SELECT run_id,checks_json FROM publication_gate ORDER BY rowid DESC LIMIT 1").fetchone()
print("run",row[0])
for ch in json.loads(row[1]):
    if ch["code"] in ("validation_date_alignment","validation_batch","validation_context"):
        print(json.dumps(ch,ensure_ascii=False)[:800])
print("ctx:",json.dumps(dict(c.execute("SELECT business_date,nav_as_of,universe_size,covered_on_as_of,coverage_pct FROM run_context_v2 ORDER BY created_at DESC LIMIT 1").fetchone()),ensure_ascii=False))
