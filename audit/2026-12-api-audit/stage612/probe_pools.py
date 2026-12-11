import json, sqlite3
db = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
db.row_factory = sqlite3.Row
rows = db.execute("SELECT context_id, business_date, nav_as_of, pools_json FROM run_context_v2 ORDER BY business_date DESC LIMIT 4").fetchall()
for r in rows:
    try:
        p = json.loads(r["pools_json"] or "{}")
    except Exception:
        p = {}
    print(r["context_id"], r["business_date"], r["nav_as_of"], sorted(p.keys()))
    cp = p.get("coverage_policy") or {}
    print("  cp:", sorted(cp.keys()))
    print("  sd:", sorted((p.get("should_disclose") or {}).keys()))
    print("  by_class:", list((cp.get("by_class") or {}).keys()))
