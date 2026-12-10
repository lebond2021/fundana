import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
for t in ("run","run_context_v2","nav_cross_check","publication","publication_gate","daily_lock"):
    print(t, [r[1] for r in conn.execute("PRAGMA table_info(%s)"%t)])
print("runs recent:", [(r["run_id"][:8], r["mode"], r["status"], r["started_at"], r["finished_at"]) for r in conn.execute("SELECT * FROM run ORDER BY started_at DESC LIMIT 12")])
print("nav_cross_check dates:", [(r[0], r[1]) for r in conn.execute("SELECT nav_date, COUNT(*) FROM nav_cross_check GROUP BY 1 ORDER BY 1 DESC LIMIT 8")])
print("publication:", [(r[0], r[1], r[2], r[3]) for r in conn.execute("SELECT publication_id, nav_as_of, status, created_at FROM publication ORDER BY created_at DESC LIMIT 6")])
print("ctx v2:", [(r[0], r[1], r[2], r[3]) for r in conn.execute("SELECT run_id, business_date, nav_as_of, status FROM run_context_v2 ORDER BY business_date DESC LIMIT 10")])
