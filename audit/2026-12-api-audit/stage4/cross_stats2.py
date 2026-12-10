import json, sqlite3, statistics, sys
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
sys.path.insert(0, "/app")
from fundana.validate import cross as cm

def q(sql,*a): return [dict(r) for r in c.execute(sql,a)]
def one(sql,*a):
    r=c.execute(sql,a).fetchone(); return dict(r) if r else {}

print("== 1. soft rel 真实分布 (12-08) ==")
rows=q("SELECT fcode,delta_abs,delta_rel,value_a,value_b,status FROM nav_cross_check"
       " WHERE business_date='2026-12-08' AND field='unit_nav' AND status='soft'")
da=sorted(r["delta_abs"] for r in rows); dr=sorted(r["delta_rel"] for r in rows)
def pct(xs,p): return xs[min(len(xs)-1,int(round(p*(len(xs)-1))))]
print("abs n",len(da),"min",da[0],"p25",pct(da,.25),"med",pct(da,.5),"p75",pct(da,.75),"p90",pct(da,.9),"p99",pct(da,.99),"max",da[-1])
print("rel n",len(dr),"min",dr[0],"p25",pct(dr,.25),"med",pct(dr,.5),"p75",pct(dr,.75),"p90",pct(dr,.9),"p99",pct(dr,.99),"max",dr[-1])
print("rel>0.01:",sum(1 for x in dr if x>0.01),"rel>0.005:",sum(1 for x in dr if x>0.005))
print("abs>0.01:",sum(1 for x in da if x>0.01),"abs>0.05:",sum(1 for x in da if x>0.05))
print("top5 by abs:",[(r["fcode"],r["delta_abs"],round(r["delta_rel"],6),r["value_a"],r["value_b"]) for r in sorted(rows,key=lambda r:-r["delta_abs"])[:5]])

print("\n== 2. soft 为何没进 pass（R1 三元组）==")
r=one("SELECT SUM(CASE WHEN delta_abs<=0.0005 THEN 1 ELSE 0 END) a,"
      " SUM(CASE WHEN delta_rel<=0.001 AND delta_abs<=0.002 THEN 1 ELSE 0 END) b,"
      " SUM(CASE WHEN delta_abs<=0.002 THEN 1 ELSE 0 END) c,"
      " SUM(CASE WHEN delta_rel<=0.001 THEN 1 ELSE 0 END) d"
      " FROM nav_cross_check WHERE business_date='2026-12-08' AND field='unit_nav' AND status='soft'")
print("abs<=0.0005",r["a"],"| rel<=0.001&abs<=0.002",r["b"],"| abs<=0.002",r["c"],"| rel<=0.001",r["d"])

print("\n== 3. 12-08 mismatch 明细 ==")
for r in q("SELECT fcode,value_a,value_b,delta_abs,delta_rel,status FROM nav_cross_check"
           " WHERE business_date='2026-12-08' AND field='unit_nav' AND status='mismatch'"):
    print(r)
print("== 3b. 12-08 date_shift/stale/undetermined 样例 ==")
for r in q("SELECT fcode,status,value_a,value_b,date_a,date_b,detail_json FROM nav_cross_check"
           " WHERE business_date='2026-12-08' AND field='unit_nav' AND status IN ('date_shift','stale','undetermined')"
           " LIMIT 5"):
    print(r)

print("\n== 4. summarize(2026-12-04) 旧行 fallback 实证 ==")
s4=cm.summarize(c,"2026-12-04")
print(json.dumps({k:s4[k] for k in ("total","by_status","comparable","mismatch","soft","soft_ratio","mismatch_ratio","by_pair_kind","date_buckets","nav_rows","same_day","same_day_ratio")},ensure_ascii=False))
print("12-04 rows by pair_kind:",q("SELECT pair_kind,field,COUNT(*) n FROM nav_cross_check WHERE business_date='2026-12-04' GROUP BY 1,2"))

print("\n== 5. 若门禁用 12-08 会怎样 ==")
s8=cm.summarize(c,"2026-12-08")
print("soft_ratio",s8["soft_ratio"],"vs 0.40 headroom pp",round((0.40-s8["soft_ratio"])*100,3))
print("mismatch_ratio",s8["mismatch_ratio"],"date_ratio",s8["date_ratio"])
print("soft/all_unit_nav",s8["soft"]/s8["nav_rows"],"soft/all_rows_12-08",3136/8939)

print("\n== 6. 12-08 basis 分布 ==")
for r in q("SELECT field,basis,status,COUNT(*) n FROM nav_cross_check WHERE business_date='2026-12-08' GROUP BY 1,2,3 ORDER BY 1,4 DESC"):
    print(r)

print("\n== 7. 跨源 summary(since=12-07) ==")
print(json.dumps(cm.cross_source_summary(c,since="2026-12-07"),ensure_ascii=False))
print("== 7b. 跨源新行 by business_date ==")
for r in q("SELECT business_date,COUNT(*) n FROM nav_cross_check WHERE pair_kind='cross_source' GROUP BY 1 ORDER BY 1 DESC LIMIT 8"):
    print(r)

print("\n== 8. 全库 tolerance 标签 ==")
for r in q("SELECT tolerance,COUNT(*) n FROM nav_cross_check GROUP BY 1 ORDER BY n DESC"):
    print(r)
