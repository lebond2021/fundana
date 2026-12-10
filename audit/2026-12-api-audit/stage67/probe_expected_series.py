import sqlite3, json, sys
sys.path.insert(0, "/app")
from fundana import navcadence
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c = conn.cursor()
series = {}
for f, d in c.execute("SELECT fcode, nav_date FROM fund_nav_daily WHERE nav_date>='2026-06-01' ORDER BY fcode, nav_date"):
    series.setdefault(f, []).append(d)
pool = {r[0] for r in c.execute("SELECT fcode FROM fund WHERE fund_status='active'")}
out = {"days": []}
for D in ("2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09"):
    covered = {r[0] for r in c.execute("SELECT fcode FROM fund_nav_daily WHERE nav_date=?", (D,))}
    exp = set()
    for f in pool:
        s = series.get(f) or []
        if not s:
            continue
        info = navcadence.classify(s, D)
        if navcadence.expected_on(info["schedule_class"], D, info.get("cadence_weekday")):
            exp.add(f)
    out["days"].append({"date": D, "pool": len(pool), "covered": len(covered & pool),
                        "pool_pct": round(100.0*len(covered & pool)/len(pool), 2),
                        "expected": len(exp), "expected_cov": len(exp & covered),
                        "expected_pct": round(100.0*len(exp & covered)/max(1, len(exp)), 2)})
print(json.dumps(out, ensure_ascii=False))
