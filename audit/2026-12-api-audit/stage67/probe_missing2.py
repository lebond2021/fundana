import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
base = ("SELECT f.fcode, COUNT(n.nav_date) AS rows FROM fund f LEFT JOIN fund_nav_daily n ON n.fcode=f.fcode"
        " AND n.nav_date<'2026-12-09' AND n.nav_date>=date('2026-12-09','-60 day')"
        " WHERE COALESCE(f.fund_status,'') NOT IN ('liquidated','merged')"
        " AND NOT EXISTS(SELECT 1 FROM fund_nav_daily c WHERE c.fcode=f.fcode AND c.nav_date='2026-12-09' AND c.unit_nav IS NOT NULL)"
        " GROUP BY f.fcode HAVING rows>=?")
out = {}
for thr in (30, 20, 10, 1):
    rows = conn.execute(base + " ORDER BY rows DESC", (thr,)).fetchall()
    out[str(thr)] = len(rows)
# 21 只里有多少是 12-08 也没有（真停更）
rows = conn.execute(base + " ORDER BY rows DESC", (30,)).fetchall()
codes = [r["fcode"] for r in rows]
q = ",".join("?"*len(codes))
have1208 = conn.execute("SELECT COUNT(DISTINCT fcode) FROM fund_nav_daily WHERE nav_date='2026-12-08' AND fcode IN (%s)" % q, codes).fetchone()[0]
print(json.dumps({"thresholds": out, "sample21_with_1208": have1208, "codes": codes}, ensure_ascii=False))
