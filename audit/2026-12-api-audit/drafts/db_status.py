import sqlite3
con = sqlite3.connect("/app/var/db/fundana.db")
print("== fund_status distribution ==")
for r in con.execute("select coalesce(fund_status,'<null>'), count(*) from fund group by 1"):
    print("  ", r)
print("== active universe vs 12-07 nav ==")
q = """select coalesce(f.fund_status,'<null>') st, count(*) n,
 sum(case when exists(select 1 from fund_nav_daily n where n.fcode=f.fcode and n.nav_date='2026-12-07' and n.unit_nav is not null) then 1 else 0 end) has
 from fund f group by 1"""
for r in con.execute(q):
    print("  ", r, "cov=%.2f%%" % (100.0*r[2]/r[1] if r[1] else 0))
print("== funds updated on 12-08 ==")
for r in con.execute("select count(*), min(updated_at), max(updated_at) from fund where updated_at like '2026-12-08%'"):
    print("  ", r)
print("== funds first_seen 12-08 ==")
for r in con.execute("select count(*) from fund where first_seen_date='2026-12-08'"):
    print("  ", r)
