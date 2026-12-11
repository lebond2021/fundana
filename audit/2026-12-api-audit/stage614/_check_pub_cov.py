import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
rows = [dict(r) for r in c.execute("SELECT generation, nav_as_of, metric_as_of, context_id, coverage_pct, coverage_qualified, coverage_basis, coverage_as_of, coverage_evidence_id FROM publication ORDER BY generation DESC LIMIT 4")]
print(json.dumps(rows, ensure_ascii=False, indent=1))
