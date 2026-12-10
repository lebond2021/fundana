import sqlite3
c=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); c.row_factory=sqlite3.Row
def q(sql,*a): return [dict(r) for r in c.execute(sql,a)]
print("== 各 status: value_a==最新净值 ==")
for r in q("""
WITH latest AS (SELECT fcode,MAX(nav_date) d FROM fund_nav_daily GROUP BY fcode)
SELECT x.status, COUNT(*) n,
 SUM(CASE WHEN ABS(x.value_a-n.unit_nav)<1e-9 THEN 1 ELSE 0 END) exact_latest,
 SUM(CASE WHEN ABS(x.value_a-n.unit_nav)<1e-9 AND x.date_a<>l.d THEN 1 ELSE 0 END) shifted_like
FROM nav_cross_check x JOIN latest l ON l.fcode=x.fcode
JOIN fund_nav_daily n ON n.fcode=l.fcode AND n.nav_date=l.d
WHERE x.business_date='2026-12-08' AND x.field='unit_nav'
GROUP BY x.status ORDER BY n DESC"""):
    print(r)
print("\n== 分母统一为 8703 ==")
print("139+3130 =",139+3130,"ratio",(139+3130)/8703)
print("\n== soft 中 shifted_like 的 delta 是否等于 12-04→12-07 涨跌 ==")
for r in q("""
WITH latest AS (SELECT fcode,MAX(nav_date) d FROM fund_nav_daily GROUP BY fcode)
SELECT x.fcode,x.value_a,x.value_b,x.delta_abs,x.delta_rel,n.unit_nav
FROM nav_cross_check x JOIN latest l ON l.fcode=x.fcode
JOIN fund_nav_daily n ON n.fcode=l.fcode AND n.nav_date=l.d
WHERE x.business_date='2026-12-08' AND x.field='unit_nav' AND x.status='soft'
 AND ABS(x.value_a-n.unit_nav)<1e-9 AND x.date_a<>l.d LIMIT 5"""):
    print(r)
