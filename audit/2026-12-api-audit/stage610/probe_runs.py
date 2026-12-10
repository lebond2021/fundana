
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, *a: [dict(r) for r in c.execute(s, a)]
print("== runs since 2026-12-10T19:00 ==")
for r in q("SELECT run_id, mode, status, started_at, finished_at, heartbeat_at, notes FROM run WHERE started_at >= '2026-12-10T19:00' ORDER BY started_at"):
    print(" ", r["started_at"], r["mode"], r["status"], "hb=" + str(r["heartbeat_at"]), (r["notes"] or "")[:100], r["run_id"])
print("== last 8 runs ==")
for r in q("SELECT run_id, mode, status, started_at, notes FROM run ORDER BY started_at DESC LIMIT 8"):
    print(" ", r["started_at"], r["mode"], r["status"], (r["notes"] or "")[:70], r["run_id"])
print("== state/context ==")
print([t for t in ("run_context","publication","app_state","scheduler_state") if c.execute("SELECT count(*) FROM sqlite_master WHERE name=?", (t,)).fetchone()[0]])
for r in q("SELECT * FROM run_context ORDER BY created_at DESC LIMIT 1"):
    print({k: r[k] for k in r if k in ("context_id","generation","business_date","created_at","policy","coverage_pct")})
for r in q("SELECT publication_id, generation, created_at FROM publication ORDER BY created_at DESC LIMIT 2"):
    print(r)
