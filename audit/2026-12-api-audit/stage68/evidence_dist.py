import json, sqlite3, sys
c = sqlite3.connect("file:%s?mode=ro" % sys.argv[1], uri=True)
day = sys.argv[2]
rows = c.execute("SELECT COALESCE(date_evidence,'NULL'), COUNT(*) FROM fund_nav_daily"
                 " WHERE nav_date=? GROUP BY 1 ORDER BY 2 DESC", (day,)).fetchall()
print(json.dumps({"date": day, "by_evidence": rows}, ensure_ascii=False))
