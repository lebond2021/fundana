
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def one(sql, args=()):
    r = conn.execute(sql, args).fetchone()
    return (dict(r) if r else None)
out = {}
row = one("SELECT context_id, run_id, pools_json, created_at FROM run_context_v2 ORDER BY created_at DESC LIMIT 1")
pools = json.loads(row["pools_json"]) if row and row["pools_json"] else {}
out["ctx"] = {"context_id": row["context_id"], "run_id": row["run_id"], "created_at": row["created_at"]}
cp = pools.get("coverage_policy", {})
out["coverage_policy_keys"] = list(cp)
out["by_class"] = cp.get("by_class")
out["legacy"] = cp.get("legacy")
out["due"] = cp.get("due")
out["full"] = cp.get("full")
out["pools_summary"] = {k: (len(v) if isinstance(v, list) else v) for k, v in pools.items() if not isinstance(v, dict)}
out["universe_cards"] = cp.get("universe")
print(json.dumps(out, ensure_ascii=False, indent=1, default=str)[:5000])
