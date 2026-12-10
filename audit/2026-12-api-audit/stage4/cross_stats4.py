import sqlite3
c=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); c.row_factory=sqlite3.Row
def q(sql,*a): return [dict(r) for r in c.execute(sql,a)]
def one(sql,*a):
    r=c.execute(sql,a).fetchone(); return dict(r) if r else {}
print("== date_a 分布（12-08 unit_nav）==")
for r in q("SELECT date_a,COUNT(*) n FROM nav_cross_check WHERE business_date='2026-12-08' AND field='unit_nav' GROUP BY 1 ORDER BY 2 DESC LIMIT 8"):
    print(r)
print("\n== 各 status 下 value_a==最新净值 的数量 ==")
print(one("""
WITH latest AS (SELECT fcode,MAX(nav_date) d FROM fund_nav_daily GROUP BY fcode)
SELECT x.status, COUNT(*) n,
 SUM(CASE WHEN ABS(x.value_a-n.unit_nav)<1e-9 THEN 1 ELSE 0 END) exact_latest,
 SUM(CASE WHEN ABS(x.value_a-n.unit_nav)<1e-9 AND x.date_a<>l.d THEN 1 ELSE 0 END) shifted_like
FROM nav_cross_check x JOIN latest l ON l.fcode=x.fcode
JOIN fund_nav_daily n ON n.fcode=l.fcode AND n.nav_date=l.d
WHERE x.business_date='2026-12-08' AND x.field='unit_nav'
GROUP BY x.status ORDER BY n DESC"""))
print("\n== 若把 soft 中 shifted_like 改判 date_shift 后的日期异常率 ==")
r=one("""
WITH latest AS (SELECT fcode,MAX(nav_date) d FROM fund_nav_daily GROUP BY fcode)
SELECT SUM(CASE WHEN x.status IN ('date_shift','stale','undetermined') THEN 1 ELSE 0 END) base,
 SUM(CASE WHEN x.status='soft' AND ABS(x.value_a-n.unit_nav)<1e-9 AND x.date_a<>l.d THEN 1 ELSE 0 END) soft_shift,
 COUNT(*) nav_rows
FROM nav_cross_check x JOIN latest l ON l.fcode=x.fcode
JOIN fund_nav_daily n ON n.fcode=l.fcode AND n.nav_date=l.d
WHERE x.business_date='2026-12-08' AND x.field='unit_nav'""")
print(r, "reclass_ratio", (r["base"]+r["soft_shift"])/r["nav_rows"])
print("\n== 12-04 快照 vs 12-07 净值：日期列是否整体滞后 ==")
print(one("""SELECT COUNT(*) n, SUM(CASE WHEN date_a='2026-12-04' THEN 1 ELSE 0 END) d1204
FROM nav_cross_check WHERE business_date='2026-12-08' AND field='unit_nav'"""))
print("\n== fund_nav_daily 最新日 ==")
for r in q("SELECT nav_date,COUNT(*) n FROM fund_nav_daily WHERE nav_date>='2026-12-01' GROUP BY 1 ORDER BY 1"):
    print(r)
