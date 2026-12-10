import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
print("xcheck business_date/date_class:", [(r[0], r[1], r[2]) for r in conn.execute("SELECT business_date, COALESCE(date_class,'-'), COUNT(*) FROM nav_cross_check GROUP BY 1,2 ORDER BY 1 DESC LIMIT 20")])
print("publication:", [(r["publication_id"][:10], r["nav_as_of"], r["status"], r["generation"], r["created_at"]) for r in conn.execute("SELECT * FROM publication ORDER BY created_at DESC LIMIT 8")])
print("publication_gate:", [(r["publication_id"][:10], r["status"], (r["blocks_json"] or "")[:120]) for r in conn.execute("SELECT * FROM publication_gate ORDER BY created_at DESC LIMIT 6")])
print("ctx v2 recent:", [(r["business_date"], r["nav_as_of"], r["status"], r["coverage_pct"], r["universe_size"]) for r in conn.execute("SELECT * FROM run_context_v2 ORDER BY business_date DESC LIMIT 10")])
print("run status counts:", [(r[0], r[1]) for r in conn.execute("SELECT mode||'/'||status, COUNT(*) FROM run GROUP BY 1")])
