import json, sqlite3
db = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
db.row_factory = sqlite3.Row
codes = [r["fcode"] for r in db.execute("SELECT fcode, COUNT(*) n, COUNT(DISTINCT unit_nav) d FROM fund_nav_daily GROUP BY fcode HAVING d=1 AND n>=30 AND MIN(unit_nav)=1.0")]
out = {"codes": codes, "detail": []}
for c in codes:
    nm = db.execute("SELECT name, estab_date FROM fund WHERE fcode=?", (c,)).fetchone()
    m = db.execute("SELECT COUNT(*) c, MIN(end_date) a, MAX(end_date) b FROM fund_metric WHERE fcode=?", (c,)).fetchone()
    try:
        dec = db.execute("SELECT COUNT(*) c FROM screening_decision WHERE fcode=?", (c,)).fetchone()["c"]
    except Exception:
        dec = None
    try:
        pick = db.execute("SELECT COUNT(*) c FROM screening_pick WHERE fcode=?", (c,)).fetchone()["c"]
    except Exception:
        pick = None
    row = {"fcode": c, "name": nm["name"] if nm else None, "estab": nm["estab_date"] if nm else None,
           "metric_rows": m["c"], "metric_span": [m["a"], m["b"]], "decisions": dec, "picks": pick}
    try:
        last = db.execute("SELECT nav_date, unit_nav, acc_nav, date_evidence FROM fund_nav_daily WHERE fcode=? ORDER BY nav_date DESC LIMIT 1", (c,)).fetchone()
        row["last_nav"] = dict(last) if last else None
    except Exception as e:
        row["last_nav"] = str(e)
    out["detail"].append(row)
print(json.dumps(out, ensure_ascii=False, indent=1)[:3000])
