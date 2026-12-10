import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c = conn.cursor()
print(json.dumps(c.execute("SELECT lock_name, owner, run_id, acquired_at, heartbeat_at, ttl_seconds, released_at, fence FROM daily_lock").fetchall(), ensure_ascii=False))
print(json.dumps(c.execute("SELECT run_id, status, started_at, finished_at, notes FROM run ORDER BY started_at DESC LIMIT 3").fetchall(), ensure_ascii=False)[:800])
