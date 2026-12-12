import json, sqlite3, os
cands = ['/backup/20261211T134800-pre-1.0.19/fundana.db', '/backup/20261211T074346-daily/fundana.db',
         '/backup/20261212T131145-periodic/fundana.db']
out = {}
for path in cands:
    try:
        c = sqlite3.connect('file:%s?mode=ro' % path, uri=True)
        c.row_factory = sqlite3.Row
        rows = [dict(r) for r in c.execute(
            "SELECT report_period, COUNT(*) n, ROUND(SUM(pct_nav),4) alloc FROM fund_holding_bond"
            " WHERE fcode='472007' GROUP BY report_period ORDER BY report_period DESC LIMIT 3")]
        out[path] = rows
    except Exception as exc:
        out[path] = {'error': '%s: %s' % (type(exc).__name__, exc)}
print(json.dumps(out, ensure_ascii=False, indent=1))
