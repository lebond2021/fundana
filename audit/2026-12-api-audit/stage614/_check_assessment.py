import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
rows = [dict(r) for r in c.execute("SELECT a.publication_id, p.generation, a.basis, a.verdict, a.coverage_pct, a.due_pct, a.legacy_pct, a.assessed_at, a.target_nav_date, a.evidence_id, a.codes_json, a.assessment_id FROM publication_assessment a LEFT JOIN publication p ON p.publication_id=a.publication_id ORDER BY p.generation")]
print(json.dumps(rows, ensure_ascii=False, indent=1))
print("count", len(rows))
