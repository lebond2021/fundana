
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
one = lambda s, p=(): c.execute(s, p).fetchone()[0]
print("fund_buyable_daily cols", [r["name"] for r in q("PRAGMA table_info(fund_buyable_daily)")])
print("rows", one("SELECT COUNT(*) FROM fund_buyable_daily"))
print("date range", one("SELECT MIN(business_date)||' -> '||MAX(business_date) FROM fund_buyable_daily"))
print("distinct dates", one("SELECT COUNT(DISTINCT business_date) FROM fund_buyable_daily"))
for r in q("SELECT business_date, COUNT(*) n FROM fund_buyable_daily GROUP BY 1 ORDER BY 1 DESC LIMIT 8"):
    print("  ", r["business_date"], r["n"])
print("buyable_state dist")
for r in q("SELECT buyable_state, COUNT(*) n FROM fund_buyable_daily GROUP BY 1 ORDER BY 2 DESC"):
    print("  ", r["buyable_state"], r["n"])
print()
print("== matured obs: buyable snapshot at cohort business_date")
rows = q("""
SELECT COALESCE(b.buyable_state,'(no_snapshot)') st, COUNT(*) n
FROM forward_observation o JOIN forward_cohort c2 ON c2.cohort_id=o.cohort_id
LEFT JOIN fund_buyable_daily b ON b.fcode=o.fcode AND b.business_date=c2.business_date
WHERE o.status='matured' GROUP BY 1 ORDER BY 2 DESC""")
for r in rows: print("  ", r["st"], r["n"])
print("== matured obs: redemption_status at cohort business_date")
rows = q("""
SELECT COALESCE(b.redemption_status,'(none)') rs, COUNT(*) n
FROM forward_observation o JOIN forward_cohort c2 ON c2.cohort_id=o.cohort_id
LEFT JOIN fund_buyable_daily b ON b.fcode=o.fcode AND b.business_date=c2.business_date
WHERE o.status='matured' GROUP BY 1 ORDER BY 2 DESC LIMIT 10""")
for r in rows: print("  ", r["rs"], r["n"])
print("== matured obs: purchase_status at cohort business_date")
rows = q("""
SELECT COALESCE(b.purchase_status,'(none)') ps, COUNT(*) n
FROM forward_observation o JOIN forward_cohort c2 ON c2.cohort_id=o.cohort_id
LEFT JOIN fund_buyable_daily b ON b.fcode=o.fcode AND b.business_date=c2.business_date
WHERE o.status='matured' GROUP BY 1 ORDER BY 2 DESC LIMIT 10""")
for r in rows: print("  ", r["ps"], r["n"])
print("== matured obs: any redemption suspension during window")
rows = q("""
SELECT COALESCE(b.redemption_status,'(none)') rs, COUNT(*) n
FROM forward_observation o
LEFT JOIN fund_buyable_daily b ON b.fcode=o.fcode AND b.business_date > o.start_date AND b.business_date <= o.end_date
WHERE o.status='matured' AND (b.redemption_status IS NOT NULL AND b.redemption_status NOT IN ('开放赎回','开放','正常',''))
GROUP BY 1 ORDER BY 2 DESC LIMIT 10""")
for r in rows: print("  ", r["rs"], r["n"])
print("== sample redemption_status values")
for r in q("SELECT DISTINCT redemption_status FROM fund_buyable_daily LIMIT 12"):
    print("  ", repr(r["redemption_status"]))
for r in q("SELECT DISTINCT purchase_status FROM fund_buyable_daily LIMIT 12"):
    print("  P", repr(r["purchase_status"]))
