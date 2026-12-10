import json, sqlite3
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row
print([dict(r) for r in conn.execute("select report_period, count(*) n from fund_scale_history group by report_period order by report_period desc limit 5")])
print([dict(r) for r in conn.execute("select report_period, count(*) n from fund_holding_bond group by report_period order by report_period desc limit 3")])
print([dict(r) for r in conn.execute("select fcode, asset_scale_billion, asset_scale_src, asset_scale_obs from fund_profile where asset_scale_billion>0 limit 3")])
print(conn.execute("select count(*) from fund_profile where asset_scale_billion>0").fetchone()[0])