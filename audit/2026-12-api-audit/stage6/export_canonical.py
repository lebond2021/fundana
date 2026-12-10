import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
codes = json.load(open("/tmp/codes.json", encoding="utf-8"))
q = "SELECT fcode, unit_nav, nav_source FROM fund_nav_daily WHERE nav_date='2026-12-08' AND fcode IN (%s)" % ",".join("?"*len(codes))
out = {r[0]: {"unit_nav": r[1], "source": r[2]} for r in c.execute(q, codes)}
# 最近一次净值（用于解释当日缺失）
q2 = ("SELECT fcode, MAX(nav_date) FROM fund_nav_daily WHERE fcode IN (%s) GROUP BY fcode" % ",".join("?"*len(codes)))
last = {r[0]: r[1] for r in c.execute(q2, codes)}
print(json.dumps({"on_date": out, "last_nav_date": last}, ensure_ascii=False))
