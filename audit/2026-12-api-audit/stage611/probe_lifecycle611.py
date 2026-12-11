
import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
def q(s,*a): return c.execute(s,a).fetchall()
base = """FROM fund f WHERE NOT EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)"""
print("no_nav_total", q("SELECT COUNT(*) "+base)[0][0])
print("by_first_seen", [tuple(r) for r in q("SELECT f.first_seen_date, COUNT(*) "+base+" GROUP BY 1 ORDER BY 2 DESC LIMIT 6")])
print("--- lifecycle of no-nav funds")
for r in q("""SELECT l.lifecycle_state, l.disclosure_state, l.availability_state,
   SUM(CASE WHEN f.name LIKE '%T' THEN 1 ELSE 0 END) AS t_suffix, COUNT(*)
   FROM fund f LEFT JOIN fund_lifecycle_state l ON l.fcode=f.fcode
   WHERE NOT EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)
   GROUP BY 1,2,3 ORDER BY 5 DESC"""):
    print(tuple(r))
print("--- 2026-12-08 cohort")
for r in q("""SELECT l.lifecycle_state, l.availability_state, COUNT(*),
   SUM(CASE WHEN f.name LIKE '%T' THEN 1 ELSE 0 END)
   FROM fund f LEFT JOIN fund_lifecycle_state l ON l.fcode=f.fcode
   WHERE NOT EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)
     AND f.first_seen_date='2026-12-08' GROUP BY 1,2"""):
    print(tuple(r))
print("--- sample 12 of 12-08 cohort")
for r in q("""SELECT f.fcode, f.name, f.estab_date, l.lifecycle_state, l.availability_state,
   json_extract(l.evidence,'$.note') note
   FROM fund f LEFT JOIN fund_lifecycle_state l ON l.fcode=f.fcode
   WHERE NOT EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)
     AND f.first_seen_date='2026-12-08' LIMIT 12"""):
    print(dict(r))
print("--- estab_date known among no-nav")
print(q("SELECT COUNT(*), SUM(CASE WHEN estab_date IS NOT NULL AND estab_date<>'' THEN 1 ELSE 0 END) "+base)[0][:])
