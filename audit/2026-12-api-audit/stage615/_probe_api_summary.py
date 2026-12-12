
import json
p = 'audit/2026-12-api-audit/stage615/_forward_summary.json'
d = json.load(open(p, encoding='utf-8'))
data = d.get('data') or d
print("top keys", list(d.keys()))
print("keys", list(data.keys()))
print("revisions", json.dumps(data.get('revisions'), ensure_ascii=False))
print("cohorts", data.get('cohorts'), "matured_formal", data.get('matured_formal_observations'), "level", data.get('evidence_level'), "months", data.get('distinct_decision_months'))
rows = data.get('rows') or []
print("rows", len(rows))
tot = {}
for r in rows:
    for k, v in (r.get('status_counts') or {}).items():
        tot[k] = tot.get(k, 0) + v
print("sum status_counts", tot, "sum", sum(tot.values()))
print("sum revised_observations", sum(r.get('revised_observations') or 0 for r in rows))
print("sample row", json.dumps(rows[0], ensure_ascii=False)[:500])
