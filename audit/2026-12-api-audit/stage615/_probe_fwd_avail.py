
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
one = lambda s, p=(): c.execute(s, p).fetchone()[0]
print("== lifecycle_state dist")
for r in q("SELECT lifecycle_state, COUNT(*) n FROM fund_lifecycle_state GROUP BY 1 ORDER BY 2 DESC LIMIT 12"):
    print("  ", r["lifecycle_state"], r["n"])
print("== availability_state dist")
for r in q("SELECT availability_state, COUNT(*) n FROM fund_lifecycle_state GROUP BY 1 ORDER BY 2 DESC LIMIT 12"):
    print("  ", r["availability_state"], r["n"])
print("== disclosure_state dist")
for r in q("SELECT disclosure_state, COUNT(*) n FROM fund_lifecycle_state GROUP BY 1 ORDER BY 2 DESC LIMIT 12"):
    print("  ", r["disclosure_state"], r["n"])
print("== checked_at range", one("SELECT MIN(checked_at)||' -> '||MAX(checked_at) FROM fund_lifecycle_state"))
print()
print("== matured obs joined to lifecycle_state availability")
for r in q("SELECT COALESCE(s.availability_state,'(none)') av, COUNT(*) n FROM forward_observation o LEFT JOIN fund_lifecycle_state s ON s.fcode=o.fcode WHERE o.status='matured' GROUP BY 1 ORDER BY 2 DESC"):
    print("  ", r["av"], r["n"])
print("== matured obs joined to lifecycle_state lifecycle_state")
for r in q("SELECT COALESCE(s.lifecycle_state,'(none)') lc, COUNT(*) n FROM forward_observation o LEFT JOIN fund_lifecycle_state s ON s.fcode=o.fcode WHERE o.status='matured' GROUP BY 1 ORDER BY 2 DESC"):
    print("  ", r["lc"], r["n"])
print()
print("== cohort business_date vs availability (buyable at freeze)")
for r in q("SELECT COALESCE(s.availability_state,'(none)') av, COUNT(*) n FROM forward_observation o JOIN forward_cohort c2 ON c2.cohort_id=o.cohort_id LEFT JOIN fund_lifecycle_state s ON s.fcode=o.fcode WHERE o.status='matured' GROUP BY 1 ORDER BY 2 DESC"):
    print("  ", r["av"], r["n"])
print("== sample availability evidence json")
for r in q("SELECT fcode, lifecycle_state, availability_state, disclosure_state, evidence FROM fund_lifecycle_state WHERE availability_state NOT IN ('open','unknown','') LIMIT 3"):
    print("  ", r["fcode"], r["lifecycle_state"], r["availability_state"], r["disclosure_state"], str(r["evidence"])[:300])
