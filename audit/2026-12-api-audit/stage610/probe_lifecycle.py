
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
def q(s,*a): return c.execute(s,a).fetchall()
base = """FROM fund f WHERE (f.estab_date IS NULL OR f.estab_date='')
  AND NOT EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)"""
print("== jbgk profile coverage (estab_date non-null) ==")
print(q("""SELECT COUNT(*), SUM(CASE WHEN j.estab_date IS NOT NULL AND j.estab_date!='' THEN 1 ELSE 0 END)
   FROM fund f LEFT JOIN src_jbgk_profile j ON j.code=f.fcode WHERE """ + base.split("WHERE ",1)[1])[0][:])
print("== pzd profile coverage ==")
print(q("""SELECT COUNT(*) FROM fund f JOIN src_pzd_profile p ON p.code=f.fcode WHERE """ + base.split("WHERE ",1)[1])[0][:])
print("== among 224 (first_seen 2026-12-08) ==")
print(q("""SELECT COUNT(*), SUM(CASE WHEN j.estab_date IS NOT NULL AND j.estab_date!='' THEN 1 ELSE 0 END)
   FROM fund f LEFT JOIN src_jbgk_profile j ON j.code=f.fcode WHERE """ + base.split("WHERE ",1)[1] + " AND f.first_seen_date='2026-12-08'")[0][:])
print("== jbgk estab sample for these ==")
for r in q("""SELECT f.fcode, f.name, j.estab_date, j.business_date, j.observed_at, p.asset_scale_billion
   FROM fund f LEFT JOIN src_jbgk_profile j ON j.code=f.fcode LEFT JOIN fund_profile p ON p.fcode=f.fcode
   WHERE """ + base.split("WHERE ",1)[1] + " LIMIT 15"):
    print(dict(r))
print("== jbgk overall estab fill rate ==")
print(q("SELECT COUNT(*), SUM(CASE WHEN estab_date IS NOT NULL AND estab_date!='' THEN 1 ELSE 0 END) FROM src_jbgk_profile")[0][:])
print("== fund estab fill rate ==")
print(q("SELECT COUNT(*), SUM(CASE WHEN estab_date IS NOT NULL AND estab_date!='' THEN 1 ELSE 0 END) FROM fund")[0][:])
print("== the 319 without estab in jbgk: profile fields ==")
for r in q("""SELECT f.fcode, f.name, j.code IS NOT NULL AS has_jbgk, j.estab_date, p.asset_scale_billion, p.asset_scale_obs, p.full_name
   FROM fund f LEFT JOIN src_jbgk_profile j ON j.code=f.fcode LEFT JOIN fund_profile p ON p.fcode=f.fcode
   WHERE """ + base.split("WHERE ",1)[1] + " AND (j.estab_date IS NULL OR j.estab_date='') LIMIT 12"):
    print(dict(r))
