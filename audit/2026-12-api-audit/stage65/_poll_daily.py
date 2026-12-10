import sqlite3, json
c = sqlite3.connect("file:/work/var/db/fundana.db?mode=ro", uri=True, timeout=5)
c.row_factory = sqlite3.Row
rid = "20261210T083117-daily-7d0820"
rows = c.execute("SELECT * FROM run_stage WHERE run_id=? ORDER BY seq", (rid,)).fetchall()
print("stages", len(rows))
for r in rows:
    d = dict(r)
    try:
        det = json.loads(d.get("detail_json") or "{}")
    except Exception:
        det = {"raw": (d.get("detail_json") or "")[:120]}
    brief = {k: det[k] for k in list(det)[:8]}
    print(" ", d["seq"], d["stage"], d["status"], json.dumps(brief, ensure_ascii=False)[:220])
