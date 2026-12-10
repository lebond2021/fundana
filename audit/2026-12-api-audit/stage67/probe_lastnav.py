import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
rows = conn.execute("SELECT f.fcode, MAX(n.nav_date) AS last_nav, COUNT(*) AS rows FROM fund f"
  " LEFT JOIN fund_nav_daily n ON n.fcode=f.fcode AND n.nav_date>='2026-09-01'"
  " WHERE COALESCE(f.fund_status,'') NOT IN ('liquidated','merged')"
  " AND NOT EXISTS(SELECT 1 FROM fund_nav_daily c WHERE c.fcode=f.fcode AND c.nav_date='2026-12-09' AND c.unit_nav IS NOT NULL)"
  " GROUP BY f.fcode HAVING rows>=20 ORDER BY last_nav DESC").fetchall()
dist = {}
for r in rows:
    key = (r["last_nav"] or "none")[:7]
    dist[key] = dist.get(key, 0) + 1
print(json.dumps({"n": len(rows), "by_month": dist,
                  "recent": [(r["fcode"], r["last_nav"], r["rows"]) for r in rows[:15]]},
                 ensure_ascii=False))
