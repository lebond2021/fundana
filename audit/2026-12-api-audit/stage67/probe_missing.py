import json, sqlite3
from pathlib import Path
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
rows = conn.execute("SELECT f.fcode, COUNT(n.nav_date) AS rows FROM fund f LEFT JOIN fund_nav_daily n ON n.fcode=f.fcode AND n.nav_date<'2026-12-09' AND n.nav_date>=date('2026-12-09','-60 day') WHERE f.type_group IN (SELECT DISTINCT type_group FROM fund) AND COALESCE(f.fund_status,'') NOT IN ('liquidated','merged') AND NOT EXISTS(SELECT 1 FROM fund_nav_daily c WHERE c.fcode=f.fcode AND c.nav_date='2026-12-09' AND c.unit_nav IS NOT NULL) GROUP BY f.fcode HAVING rows>=30 ORDER BY rows DESC LIMIT 60").fetchall()
print(json.dumps({"n": len(rows), "top": [(r["fcode"], r["rows"]) for r in rows[:20]]}, ensure_ascii=False))
