import json, sqlite3, sys
c = sqlite3.connect("file:%s?mode=ro" % sys.argv[1], uri=True)
q = lambda s: [dict(zip(("k", "n"), r)) for r in c.execute(s)]
out = {"invalid_total": q("SELECT 'all', COUNT(*) FROM fund_metric_invalid"),
       "invalid_by_reason": q("SELECT invalid_reason, COUNT(*) FROM fund_metric_invalid GROUP BY 1 ORDER BY 2 DESC"),
       "invalid_by_contract": q("SELECT formula_contract, COUNT(*) FROM fund_metric_invalid GROUP BY 1 ORDER BY 2 DESC")}
print(json.dumps(out, ensure_ascii=False, indent=2))
