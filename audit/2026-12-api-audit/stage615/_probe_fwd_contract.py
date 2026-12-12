
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
one = lambda s, p=(): c.execute(s, p).fetchone()[0]
print("publication cols", [r["name"] for r in q("PRAGMA table_info(publication)")])
for r in q("SELECT * FROM publication ORDER BY rowid DESC LIMIT 3"):
    d = dict(r)
    print("PUB", {k: (str(v)[:40] if v is not None else None) for k, v in d.items() if k in ("publication_id","revision_id","created_at","business_date","run_id","status","name")})
print()
print("revision publication_id", one("SELECT DISTINCT publication_id FROM forward_observation_revision"))
print("exists in publication?", one("SELECT COUNT(*) FROM publication WHERE publication_id=(SELECT DISTINCT publication_id FROM forward_observation_revision)"))
print()
print("cohort freeze_json keys for revised cohort")
fj = json.loads(one("SELECT freeze_json FROM forward_cohort WHERE cohort_id='20261112T073236-screen-34e360'"))
print(" ", {k: fj[k] for k in fj if k in ("formula_contract","config_hash","code_version","risk_free_rate","source","is_revision","frozen_at")})
print()
print("== revision rows: contract/config hash present?")
cols = [r["name"] for r in q("PRAGMA table_info(forward_observation_revision)")]
print(" ", cols)
print("  has_formula_contract", "formula_contract" in cols, "has_config_hash", "config_hash" in cols, "has_input_hash", any("hash" in x for x in cols))
print()
print("== idempotency: rows whose judgment unchanged but payload advanced (end_date newer than computed_at date)")
print("  ", one("SELECT COUNT(*) FROM forward_observation WHERE status='matured' AND substr(end_date,1,10) > substr(computed_at,1,10)"))
print("  of those revision_no=0:", one("SELECT COUNT(*) FROM forward_observation WHERE status='matured' AND substr(end_date,1,10) > substr(computed_at,1,10) AND revision_no=0"))
print("  of those revision_no>0:", one("SELECT COUNT(*) FROM forward_observation WHERE status='matured' AND substr(end_date,1,10) > substr(computed_at,1,10) AND revision_no>0"))
print()
print("== matured rows where computed_at = maturity-ish date distribution")
for r in q("SELECT substr(computed_at,1,10) d, COUNT(*) n FROM forward_observation WHERE status='matured' GROUP BY 1 ORDER BY 1"):
    print("   ", r["d"], r["n"])
