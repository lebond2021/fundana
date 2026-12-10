
import sqlite3
c = sqlite3.connect("/app/var/db/fundana.db")
q = lambda s,p=(): [tuple(r) for r in c.execute(s,p)]
print("lifecycle sample:", q("SELECT * FROM fund_lifecycle LIMIT 3"))
print("lifecycle status:", q("SELECT status, COUNT(*) FROM fund_lifecycle GROUP BY 1"))
print("liquidated funds with lifecycle date:", q("SELECT COUNT(DISTINCT f.fcode) FROM fund f JOIN fund_lifecycle l ON l.fcode=f.fcode WHERE f.fund_status='liquidated' AND l.status='liquidated'"))
for d in ("2026-12-07","2026-12-04","2026-12-03","2026-12-02"):
    denom = q("""SELECT COUNT(*) FROM fund f WHERE f.fund_status='active' AND (
        (f.estab_date IS NOT NULL AND f.estab_date <= date(?, '-90 day'))
        OR (f.estab_date IS NULL AND EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode AND n.nav_date <= ?)))""", (d,d))[0][0]
    cov = q("""SELECT COUNT(DISTINCT n.fcode) FROM fund_nav_daily n JOIN fund f ON f.fcode=n.fcode
        WHERE n.nav_date=? AND f.fund_status='active' AND (
        (f.estab_date IS NOT NULL AND f.estab_date <= date(?, '-90 day'))
        OR (f.estab_date IS NULL AND EXISTS (SELECT 1 FROM fund_nav_daily n2 WHERE n2.fcode=f.fcode AND n2.nav_date <= ?)))""", (d,d,d))[0][0]
    print(d, "denom", denom, "covered", cov, "pct", round(100.0*cov/denom,2))
print("--- exclusion accounting on 12-07 ---")
print("active total", q("SELECT COUNT(*) FROM fund WHERE fund_status='active'")[0][0])
print("excl open period (estab>09-08)", q("SELECT COUNT(*) FROM fund WHERE fund_status='active' AND estab_date > '2026-09-08'")[0][0])
print("excl null estab & no nav", q("SELECT COUNT(*) FROM fund WHERE fund_status='active' AND estab_date IS NULL AND NOT EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=fund.fcode)")[0][0])
print("null estab with nav (in denom)", q("SELECT COUNT(*) FROM fund WHERE fund_status='active' AND estab_date IS NULL AND EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=fund.fcode)")[0][0])
print("--- open period sensitivity on 12-07 ---")
for g in (30,60,90,120,180):
    denom = q(f"""SELECT COUNT(*) FROM fund f WHERE f.fund_status='active' AND (
        (f.estab_date IS NOT NULL AND f.estab_date <= date('2026-12-07','-{g} day'))
        OR (f.estab_date IS NULL AND EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode AND n.nav_date <= '2026-12-07')))""")[0][0]
    cov = q(f"""SELECT COUNT(DISTINCT n.fcode) FROM fund_nav_daily n JOIN fund f ON f.fcode=n.fcode
        WHERE n.nav_date='2026-12-07' AND f.fund_status='active' AND (
        (f.estab_date IS NOT NULL AND f.estab_date <= date('2026-12-07','-{g} day'))
        OR (f.estab_date IS NULL AND EXISTS (SELECT 1 FROM fund_nav_daily n2 WHERE n2.fcode=f.fcode AND n2.nav_date <= '2026-12-07')))""")[0][0]
    print("grace",g,"denom",denom,"cov",cov,"pct",round(100.0*cov/denom,2))
