import sqlite3, json
c = sqlite3.connect("file:/p/db/fundana.db?mode=ro", uri=True)
print(json.dumps({
 "gens": [r[0] for r in c.execute("SELECT generation FROM publication ORDER BY generation DESC LIMIT 3")],
 "m1204": c.execute("SELECT COUNT(*), MIN(computed_at), MAX(computed_at) FROM fund_metric WHERE end_date='2026-12-04'").fetchone(),
 "journal": c.execute("PRAGMA journal_mode").fetchone(),
}))
