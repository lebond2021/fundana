import sqlite3, json
c=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); c.row_factory=sqlite3.Row
def q(sql,*a): return [dict(r) for r in c.execute(sql,a)]
def one(sql,*a):
    r=c.execute(sql,a).fetchone(); return dict(r) if r else {}

print("== soft 行的 date_a 分布 ==")
for r in q("SELECT date_a, COUNT(*) n FROM nav_cross_check WHERE business_date='2026-12-08' AND field='unit_nav' AND status='soft' GROUP BY 1 ORDER BY 2 DESC LIMIT 10"):
    print(r)

print("\n== soft: value_a 是否等于该基金最新净值 ==")
sql = """
WITH latest AS (
  SELECT fcode, MAX(nav_date) d FROM fund_nav_daily GROUP BY fcode
)
SELECT COUNT(*) n,
 SUM(CASE WHEN ABS(x.value_a - n.unit_nav) < 1e-9 THEN 1 ELSE 0 END) exact_latest,
 SUM(CASE WHEN ABS(x.value_a - n.unit_nav) < 1e-9 AND x.date_a <> l.d THEN 1 ELSE 0 END) exact_latest_label_old,
 SUM(CASE WHEN ABS(x.value_a - n.unit_nav) <= 0.0005 THEN 1 ELSE 0 END) within_strict_abs
FROM nav_cross_check x
JOIN latest l ON l.fcode=x.fcode
JOIN fund_nav_daily n ON n.fcode=l.fcode AND n.nav_date=l.d
WHERE x.business_date='2026-12-08' AND x.field='unit_nav' AND x.status='soft'
"""
print(one(sql))

print("\n== 对照组 pass 行 ==")
sql2 = sql.replace("x.status='soft'","x.status='pass'")
print(one(sql2))

print("\n== soft 行 detail_json 示例 ==")
for r in q("SELECT fcode,value_a,value_b,date_a,date_b,detail_json FROM nav_cross_check WHERE business_date='2026-12-08' AND field='unit_nav' AND status='soft' LIMIT 3"):
    print(r)

print("\n== soft 行里 value_a==最新净值 的 delta 分布 ==")
rows=q("""
WITH latest AS (SELECT fcode, MAX(nav_date) d FROM fund_nav_daily GROUP BY fcode)
SELECT x.fcode,x.value_a,x.value_b,x.delta_abs,x.delta_rel,x.date_a,l.d latest_d,n.unit_nav
FROM nav_cross_check x JOIN latest l ON l.fcode=x.fcode
JOIN fund_nav_daily n ON n.fcode=l.fcode AND n.nav_date=l.d
WHERE x.business_date='2026-12-08' AND x.field='unit_nav' AND x.status='soft'
 AND ABS(x.value_a-n.unit_nav)<1e-9""")
print("n",len(rows))
if rows:
    ds=sorted(r["delta_abs"] for r in rows)
    print("delta min/med/max",ds[0],ds[len(ds)//2],ds[-1])
    print("latest_d 分布",{d:sum(1 for r in rows if r['latest_d']==d) for d in set(r['latest_d'] for r in rows)})
    print("date_a 分布",{d:sum(1 for r in rows if r['date_a']==d) for d in set(r['date_a'] for r in rows)})

print("\n== 全库：soft 行 value_a==最新净值 的占比 ==")
print(one("""
WITH latest AS (SELECT fcode, MAX(nav_date) d FROM fund_nav_daily GROUP BY fcode)
SELECT COUNT(*) n,
 SUM(CASE WHEN ABS(x.value_a-n.unit_nav)<1e-9 THEN 1 ELSE 0 END) exact_latest
FROM nav_cross_check x JOIN latest l ON l.fcode=x.fcode
JOIN fund_nav_daily n ON n.fcode=l.fcode AND n.nav_date=l.d
WHERE x.status='soft'"""))

print("\n== date_shift 54 行：date_a=date_b=12-04 但 value 匹配 12-07 ==")
print(one("""SELECT COUNT(*) n, SUM(CASE WHEN detail_json LIKE '%value_matches_nav_date%' THEN 1 ELSE 0 END) has_note
FROM nav_cross_check WHERE business_date='2026-12-08' AND field='unit_nav' AND status='date_shift'"""))
