
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def one(sql, args=()):
    r = conn.execute(sql, args).fetchone()
    return (dict(r) if r else None)
row = one("SELECT pools_json FROM run_context_v2 ORDER BY created_at DESC LIMIT 1")
pools = json.loads(row["pools_json"])
cp = pools["coverage_policy"]
scal = {k: v for k, v in cp.items() if not isinstance(v, (list, dict))}
print(json.dumps(scal, ensure_ascii=False, indent=1, default=str))
print("candidates:", len(cp.get("candidates") or []))
print("preview:", json.dumps(cp.get("candidate_preview"), ensure_ascii=False)[:300])
print("params:", json.dumps(cp.get("params"), ensure_ascii=False))
