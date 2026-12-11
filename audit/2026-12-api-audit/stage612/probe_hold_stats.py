
import sqlite3, sys, json
p=sys.argv[1] if len(sys.argv)>1 else 'file:/app/var/db/fundana.db?mode=ro'
c=sqlite3.connect(p if p.startswith('file:') else 'file:'+p+'?mode=ro',uri=True); c.row_factory=sqlite3.Row
W="report_period='2026Q3'"
print('rows',c.execute(f"SELECT count(*) FROM fund_holding_bond WHERE {W}").fetchone()[0])
print('funds',c.execute(f"SELECT count(DISTINCT fcode) FROM fund_holding_bond WHERE {W}").fetchone()[0])
print('null pct',c.execute(f"SELECT count(*) FROM fund_holding_bond WHERE {W} AND pct_nav IS NULL").fetchone()[0])
print('pct<=0',c.execute(f"SELECT count(*) FROM fund_holding_bond WHERE {W} AND pct_nav<=0").fetchone()[0])
print('null mv',c.execute(f"SELECT count(*) FROM fund_holding_bond WHERE {W} AND market_value_wan IS NULL").fetchone()[0])
print('bond_class',[tuple(r) for r in c.execute(f"SELECT bond_class,count(*) FROM fund_holding_bond WHERE {W} GROUP BY 1 ORDER BY 2 DESC")])
print('rows/fund hist',[tuple(r) for r in c.execute(f"SELECT n,count(*) FROM (SELECT fcode,count(*) n FROM fund_holding_bond WHERE {W} GROUP BY 1) GROUP BY n ORDER BY n LIMIT 40")])
print('sum pct per fund buckets',[tuple(r) for r in c.execute(f"SELECT CASE WHEN s<50 THEN '<50' WHEN s<90 THEN '50-90' WHEN s<100 THEN '90-100' WHEN s<=101 THEN '100-101' ELSE '>101' END b,count(*) FROM (SELECT fcode,sum(coalesce(pct_nav,0)) s FROM fund_holding_bond WHERE {W} GROUP BY 1) GROUP BY b")])
