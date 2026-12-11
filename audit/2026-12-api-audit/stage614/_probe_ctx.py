import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
r = conn.execute("SELECT * FROM run_context_v2 WHERE context_id=?", ("9e1bf771e70f5d8d77fdee306db2986c",)).fetchone()
out = {}
if r:
    d = dict(r)
    ev = d.pop("coverage_evidence_json", None)
    pools = d.pop("pools_json", None)
    out["ctx"] = d
    out["evidence"] = json.loads(ev) if ev else None
    if pools:
        p = json.loads(pools)
        out["pools_keys"] = sorted(p.keys())
        out["coverage_policy"] = p.get("coverage_policy")
        sd = p.get("should_disclose") or {}
        out["should_disclose"] = {k: v for k, v in sd.items() if not isinstance(v, (list, dict))}
print(json.dumps(out, ensure_ascii=False, default=str)[:6000])
