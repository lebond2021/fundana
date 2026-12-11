import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, p=()):
    return [dict(r) for r in conn.execute(sql, p)]
out = {}
out["cols_lifecycle"] = [r["name"] for r in q("PRAGMA table_info(fund_lifecycle_state)")]
out["lifecycle_sample"] = q("SELECT * FROM fund_lifecycle_state LIMIT 3")
names = [r["name"] for r in q("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%migrat%'")]
out["migration_tables"] = names
for n in names:
    out["mig_" + n] = q("SELECT * FROM " + n + " ORDER BY rowid DESC LIMIT 2")
out["cols_fwd_rev"] = [r["name"] for r in q("PRAGMA table_info(forward_observation_revision)")]
out["fwd_rev_count"] = q("SELECT COUNT(*) n FROM forward_observation_revision")[0]["n"]
out["fwd_cohort_rev"] = q("SELECT COALESCE(is_revision,0) r, COUNT(*) n FROM forward_cohort GROUP BY r")
print(json.dumps(out, ensure_ascii=False, default=str))
