import json, sqlite3
db = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
db.row_factory = sqlite3.Row
TARGET = "2026-12-10"
rows = db.execute(
    "SELECT fcode, unit_nav, acc_nav, date_evidence, nav_source FROM fund_nav_daily WHERE nav_date=?", (TARGET,)).fetchall()
flat = [dict(r) for r in rows if r["unit_nav"] == 1.0]
out = {"target": TARGET, "nav_rows": len(rows), "flat_1_0000": len(flat), "sample": [], "by_source": {}, "by_evidence": {}}
for r in flat:
    k = r["nav_source"] or "null"
    out["by_source"][k] = out["by_source"].get(k, 0) + 1
    k2 = r["date_evidence"] or "null"
    out["by_evidence"][k2] = out["by_evidence"].get(k2, 0) + 1
for r in flat[:12]:
    n = db.execute("SELECT COUNT(*) c, MIN(nav_date) a, MAX(nav_date) b, COUNT(DISTINCT unit_nav) d FROM fund_nav_daily WHERE fcode=?", (r["fcode"],)).fetchone()
    nm = db.execute("SELECT name, estab_date, first_seen_date FROM fund WHERE fcode=?", (r["fcode"],)).fetchone()
    out["sample"].append({"fcode": r["fcode"], "name": (nm["name"] if nm else None),
                          "estab": (nm["estab_date"] if nm else None),
                          "first_seen": (nm["first_seen_date"] if nm else None),
                          "rows": n["c"], "first": n["a"], "last": n["b"], "distinct_nav": n["d"]})
out["flat_all_dates"] = [dict(r) for r in db.execute(
    "SELECT nav_date, COUNT(*) c FROM fund_nav_daily WHERE unit_nav=1.0 GROUP BY nav_date ORDER BY nav_date DESC LIMIT 8")]
print(json.dumps(out, ensure_ascii=False, indent=1))
