
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
one = lambda s, p=(): c.execute(s, p).fetchone()[0]
print("fund_lifecycle_state cols", [r["name"] for r in q("PRAGMA table_info(fund_lifecycle_state)")], "rows", one("SELECT COUNT(*) FROM fund_lifecycle_state"))
print("fund_lifecycle status dist")
for r in q("SELECT status, COUNT(*) n FROM fund_lifecycle GROUP BY 1 ORDER BY 2 DESC"):
    print("  ", r["status"], r["n"])
print()
print("matured obs of funds whose lifecycle status != normal")
for r in q("SELECT COALESCE(l.status,'(none)') st, COUNT(*) n FROM forward_observation o LEFT JOIN fund_lifecycle l ON l.fcode=o.fcode WHERE o.status='matured' GROUP BY 1 ORDER BY 2 DESC"):
    print("  ", r["st"], r["n"])
print("distinct matured fcodes", one("SELECT COUNT(DISTINCT fcode) FROM forward_observation WHERE status='matured'"))
print("matured fcodes with lifecycle row", one("SELECT COUNT(DISTINCT o.fcode) FROM forward_observation o JOIN fund_lifecycle l ON l.fcode=o.fcode WHERE o.status='matured'"))
print()
print("matured obs where lifecycle effective_date within window")
for r in q("SELECT l.status st, COUNT(*) n FROM forward_observation o JOIN fund_lifecycle l ON l.fcode=o.fcode WHERE o.status='matured' AND l.effective_date IS NOT NULL AND l.effective_date >= o.start_date AND l.effective_date <= o.end_date GROUP BY 1 ORDER BY 2 DESC"):
    print("  ", r["st"], r["n"])
print()
print("matured obs with last_nav_date < end_date")
print("  ", one("SELECT COUNT(*) FROM forward_observation o JOIN fund_lifecycle l ON l.fcode=o.fcode WHERE o.status='matured' AND l.last_nav_date IS NOT NULL AND l.last_nav_date < o.end_date"))
print("matured obs max_gap_days distribution")
for r in q("SELECT CASE WHEN max_gap_days<=3 THEN 'le3' WHEN max_gap_days<=7 THEN '4-7' WHEN max_gap_days<=14 THEN '8-14' WHEN max_gap_days<=30 THEN '15-30' ELSE 'gt30' END b, COUNT(*) n FROM forward_observation WHERE status='matured' GROUP BY 1 ORDER BY 2 DESC"):
    print("  ", r["b"], r["n"])
print("matured n_obs distribution")
for r in q("SELECT n_obs, COUNT(*) n FROM forward_observation WHERE status='matured' GROUP BY 1 ORDER BY 1"):
    print("  n_obs=%s %s" % (r["n_obs"], r["n"]))
