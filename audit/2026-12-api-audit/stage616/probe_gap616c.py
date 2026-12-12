import json, sqlite3
p = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); p.row_factory = sqlite3.Row
ctx = p.execute("SELECT context_id, business_date FROM run_context_v2 ORDER BY created_at DESC LIMIT 1").fetchone()
bd = ctx['business_date']
sql = """
SELECT COALESCE(s.disclosure_expected,'na') expected, COALESCE(s.lifecycle_state,'na') lifecycle,
       COUNT(*) n,
       SUM(CASE WHEN nv.fcode IS NULL THEN 1 ELSE 0 END) missing
FROM universe_scope_v2 s
LEFT JOIN (SELECT DISTINCT fcode FROM fund_nav_daily WHERE nav_date=?) nv ON nv.fcode=s.fcode
WHERE s.context_id=? AND s.included=1
GROUP BY expected, lifecycle ORDER BY missing DESC, n DESC
"""
rows = [dict(r) for r in p.execute(sql, (bd, ctx['context_id']))]
tot = sum(r['n'] for r in rows); miss = sum(r['missing'] for r in rows)
by_expected = {}
for r in rows:
    k = r['expected']
    a = by_expected.setdefault(k, {'n': 0, 'missing': 0})
    a['n'] += r['n']; a['missing'] += r['missing']
print(json.dumps({'context': dict(ctx), 'business_date': bd, 'included': tot, 'missing': miss,
                  'by_expected': by_expected, 'detail': rows[:25]}, ensure_ascii=False, indent=1))
