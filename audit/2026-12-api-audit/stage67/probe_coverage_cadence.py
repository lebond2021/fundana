import sqlite3, json, sys
sys.path.insert(0, "/app")
from fundana import navcadence
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c = conn.cursor()
D = "2026-12-09"
pool = [r[0] for r in c.execute("SELECT fcode FROM universe_scope WHERE business_date=? AND reason='included'", ("2026-12-09",))]
if not pool:
    pool = [r[0] for r in c.execute("SELECT fcode FROM fund WHERE fund_status='active'")]
pool = set(pool)
covered = {r[0] for r in c.execute("SELECT fcode FROM fund_nav_daily WHERE nav_date=?", (D,))}
series = {}
for f, d in c.execute("SELECT fcode, nav_date FROM fund_nav_daily WHERE nav_date>='2026-06-01' ORDER BY fcode, nav_date"):
    series.setdefault(f, []).append(d)
by_cad = {}
exp = set()
for f in pool:
    s = series.get(f) or []
    info = navcadence.classify(s, D) if s else {"schedule_class": "no_series", "cadence_weekday": None}
    cad = info["schedule_class"]
    b = by_cad.setdefault(cad, {"n": 0, "cov": 0, "expected": 0})
    b["n"] += 1
    if f in covered:
        b["cov"] += 1
    if navcadence.expected_on(cad, D, info.get("cadence_weekday")):
        b["expected"] += 1
        exp.add(f)
out = {
    "date": D,
    "pool": len(pool),
    "covered_in_pool": len(covered & pool),
    "pool_coverage_pct": round(100.0*len(covered & pool)/len(pool), 2),
    "expected": len(exp),
    "expected_covered": len(exp & covered),
    "expected_coverage_pct": round(100.0*len(exp & covered)/max(1, len(exp)), 2),
    "by_cadence": by_cad,
}
print(json.dumps(out, ensure_ascii=False))
