
import sqlite3, json
from datetime import date
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
one = lambda s, p=(): c.execute(s, p).fetchone()[0]
print("fund_nav_daily cols", [r["name"] for r in q("PRAGMA table_info(fund_nav_daily)")])

def chain(rows):
    w = 1.0; peak = 1.0; mdd = 0.0; prev = None; used = 0
    for r in rows:
        g = r["growth_pct"]
        if g is None and prev and r["unit_nav"]:
            g = (r["unit_nav"]/prev - 1.0)*100.0
        if g is not None:
            w *= 1.0 + float(g)/100.0
            peak = max(peak, w)
            if peak > 0: mdd = max(mdd, 1.0 - w/peak)
            used += 1
        if r["unit_nav"]: prev = float(r["unit_nav"])
    return (w-1.0)*100.0, mdd, used

codes = ["001751","001752","675011","018596","018595","020582","162210","162299"]
print()
print("== recompute windows for top8 (start 2026-11-12)")
for f in codes:
    rows = [dict(r) for r in q("SELECT nav_date, unit_nav, growth_pct FROM fund_nav_daily WHERE fcode=? AND nav_date > '2026-11-11' AND nav_date <= '2026-12-11' ORDER BY nav_date", (f,))]
    a = [r for r in rows if r["nav_date"] <= "2026-12-10"]
    b = rows
    ra = chain(a); rb = chain(b)
    has1211 = any(r["nav_date"] == "2026-12-11" for r in rows)
    g1211 = [r["growth_pct"] for r in rows if r["nav_date"] == "2026-12-11"]
    print("  %s pts=%s has1211=%s g1211=%s recalc_to_1210=%.6f recalc_to_1211=%.6f" % (f, len(rows), has1211, g1211, ra[0], rb[0]))
print()
print("== revised cohort: how many matured have a 2026-12-11 nav")
print("  matured_in_cohort", one("SELECT COUNT(*) FROM forward_observation WHERE cohort_id='20261112T073236-screen-34e360' AND status='matured'"))
print("  matured_with_nav_1211", one("SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id='20261112T073236-screen-34e360' AND o.status='matured' AND EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=o.fcode AND n.nav_date='2026-12-11')"))
print("  revised", one("SELECT COUNT(*) FROM forward_observation WHERE cohort_id='20261112T073236-screen-34e360' AND revision_no>0"))
print("  revised_with_nav_1211", one("SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id='20261112T073236-screen-34e360' AND o.revision_no>0 AND EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=o.fcode AND n.nav_date='2026-12-11')"))
print("  matured_no_nav_1211_but_not_revised", one("SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id='20261112T073236-screen-34e360' AND o.status='matured' AND o.revision_no=0 AND NOT EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=o.fcode AND n.nav_date='2026-12-11')"))
print()
print("== nav_daily 2026-12-11 coverage")
print("  funds_with_nav_1211", one("SELECT COUNT(*) FROM fund_nav_daily WHERE nav_date='2026-12-11'"))
print("  funds_with_nav_1210", one("SELECT COUNT(*) FROM fund_nav_daily WHERE nav_date='2026-12-10'"))
print("== roles of top8 in cohort")
for f in codes:
    rows = q("SELECT role FROM forward_member WHERE cohort_id='20261112T073236-screen-34e360' AND fcode=?", (f,))
    print("  ", f, [r["role"] for r in rows])
