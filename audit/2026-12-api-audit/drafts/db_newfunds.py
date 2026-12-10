import sqlite3
con = sqlite3.connect("/app/var/db/fundana.db")
q = """select count(*) n,
 sum(case when exists(select 1 from fund_nav_daily x where x.fcode=f.fcode) then 1 else 0 end) any_nav,
 sum(case when exists(select 1 from fund_nav_daily x where x.fcode=f.fcode and x.nav_date='2026-12-07') then 1 else 0 end) nav_1207
 from fund f where f.first_seen_date='2026-12-08'"""
print("new funds 12-08:", con.execute(q).fetchone())
print("first_seen distribution (top):")
for r in con.execute("select first_seen_date, count(*) from fund group by 1 order by 2 desc limit 6"):
    print("  ", r)
print("\ncoverage if excluding 12-08 new funds:")
tot = con.execute("select count(*) from fund where fund_status='active' and first_seen_date<'2026-12-08'").fetchone()[0]
cov = con.execute("""select count(distinct n.fcode) from fund_nav_daily n join fund f on f.fcode=n.fcode
 where n.nav_date='2026-12-07' and n.unit_nav is not null and f.fund_status='active' and f.first_seen_date<'2026-12-08'""").fetchone()[0]
print("  universe=%d nav=%d cov=%.2f%%" % (tot, cov, 100.0*cov/tot))
