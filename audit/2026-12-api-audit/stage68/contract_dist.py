import json, sqlite3, sys
for tag, p in (("old", sys.argv[1]), ("new", sys.argv[2])):
    c = sqlite3.connect("file:%s?mode=ro" % p, uri=True)
    rows = [dict(zip(("contract", "n"), r)) for r in c.execute(
        "SELECT formula_contract, COUNT(*) FROM fund_metric GROUP BY 1 ORDER BY 2 DESC")]
    daily = [dict(zip(("contract", "n"), r)) for r in c.execute(
        "SELECT formula_contract, COUNT(*) FROM fund_metric_daily GROUP BY 1 ORDER BY 2 DESC")]
    print(json.dumps({tag: {"fund_metric": rows, "fund_metric_daily": daily}},
                     ensure_ascii=False, indent=2))
    c.close()
