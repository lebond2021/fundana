
import json, sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory=sqlite3.Row
row = c.execute("SELECT publication_id, generation, nav_as_of, pools_json FROM publication ORDER BY generation DESC LIMIT 1").fetchone()
print("pub", dict(row) if row else None and {k:v for k,v in dict(row).items() if k!='pools_json'})
pj = json.loads(row["pools_json"]) if row and row["pools_json"] else {}
print("pools keys", sorted(pj.keys())[:40])
cp = pj.get("coverage_policy") or {}
print("coverage_policy keys", sorted(cp.keys()))
for k,v in cp.items():
    if isinstance(v, list): print(k, "list", len(v), v[:3])
    elif isinstance(v, dict): print(k, "dict", sorted(v.keys())[:15])
    else: print(k, v)
print("universe_scope_v2 cols", [r[1] for r in c.execute("PRAGMA table_info(universe_scope_v2)")])
print("scope states", [dict(r) for r in c.execute("SELECT lifecycle_state, disclosure_expected, COUNT(*) n FROM universe_scope_v2 GROUP BY 1,2")][:10])
