import sqlite3, json, random
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
bd, cid = "2026-12-08", "b1799ce03464e95a2640773c833799d2"
random.seed(20261209)
out = {"business_date": bd, "context_id": cid, "strata": {}}
spec = [("screening", 120), ("missing_on_as_of", 30), ("never_nav", 20), ("historical_gap", 20), ("new_fund", 10)]
for name, n in spec:
    if name == "screening":
        rows = c.execute("SELECT fcode FROM universe_scope_v2 WHERE context_id=? AND pool='screening'", (cid,)).fetchall()
        allc = [r["fcode"] for r in rows]
    elif name == "new_fund":
        rows = c.execute("SELECT fcode FROM universe_scope_v2 WHERE context_id=? AND reason='discovered_today'", (cid,)).fetchall()
        allc = [r["fcode"] for r in rows]
    else:
        rows = c.execute("SELECT fcode FROM nav_gap_queue WHERE reason=? ORDER BY priority, gap_date LIMIT 500", (name,)).fetchall()
        allc = [r["fcode"] for r in rows]
    codes = random.sample(allc, min(n, len(allc)))
    out["strata"][name] = {"codes": codes, "sampled": len(codes), "population": len(allc)}
print(json.dumps(out, ensure_ascii=False))
