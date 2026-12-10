import sqlite3
con = sqlite3.connect("/app/var/db/fundana.db")
print("== fund_holding_bond ==")
print(" distinct funds:", con.execute("select count(distinct fcode) from fund_holding_bond").fetchone()[0])
print(" periods:", [r for r in con.execute("select report_period, count(distinct fcode) from fund_holding_bond group by 1 order by 1 desc limit 5")])
print(" bond_class:", [r for r in con.execute("select bond_class, count(*) from fund_holding_bond group by 1 order by 2 desc limit 8")])
print(" latest-period funds with >=5 bonds:", con.execute("""select count(*) from (select fcode from fund_holding_bond where report_period=(select max(report_period) from fund_holding_bond) group by fcode having count(*)>=5)""").fetchone()[0])
print(" pct_nav sum stats (latest period):", con.execute("""select round(min(s),3), round(avg(s),3), round(max(s),3) from (select fcode, sum(pct_nav) s from fund_holding_bond where report_period=(select max(report_period) from fund_holding_bond) group by fcode)""").fetchone())
print("\n== market_index_daily ==")
for r in con.execute("select index_code, count(*), min(trade_date), max(trade_date), source_id from market_index_daily group by 1 order by 2 desc"):
    print("  ", r)
print("\n== fund_holding_policy sample ==")
for r in con.execute("select * from fund_holding_policy limit 3"):
    print("  ", r)
