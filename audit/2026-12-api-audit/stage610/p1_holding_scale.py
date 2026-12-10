# -*- coding: utf-8 -*-
import json, sqlite3
from collections import defaultdict
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
q = lambda s,a=(): conn.execute(s,a).fetchall()
out={}
agg = q("""SELECT fcode, SUM(pct_nav) s, MAX(pct_nav) m, COUNT(*) n FROM fund_holding_bond
            WHERE report_period='2026Q3' GROUP BY fcode""")
out["q3_funds"]=len(agg)
out["sum_gt_100"]=sum(1 for r in agg if (r["s"] or 0)>100.5)
out["sum_gt_120"]=sum(1 for r in agg if (r["s"] or 0)>120.5)
out["max_gt_100"]=sum(1 for r in agg if (r["m"] or 0)>100.5)
out["sum_median"]=sorted(r["s"] or 0 for r in agg)[len(agg)//2]
# 每个份额是否重复：同一 bond_code 在同一 fcode 重复行？
out["dup_bond_rows"]=q("""SELECT COUNT(*) n FROM (SELECT fcode, report_period, bond_code, COUNT(*) c
   FROM fund_holding_bond WHERE report_period='2026Q3' GROUP BY fcode, bond_code HAVING c>1)""")[0]["n"]
# 份额共享：同 family 内 fcode 的持仓行是否完全相同（同一基金多份额重复披露）
out["family_dup_example"]= [dict(r) for r in q("""SELECT h.fcode, COUNT(*) n, ROUND(SUM(h.pct_nav),2) s
   FROM fund_holding_bond h WHERE h.report_period='2026Q3' AND h.fcode IN ('003155','017677')
   GROUP BY h.fcode""")]
# 持仓 pct_nav 分布
out["pct_nav_buckets"]=[dict(r) for r in q("""SELECT CASE
   WHEN pct_nav<0 THEN '<0' WHEN pct_nav<=10 THEN '0-10' WHEN pct_nav<=30 THEN '10-30'
   WHEN pct_nav<=60 THEN '30-60' WHEN pct_nav<=100 THEN '60-100' ELSE '>100' END b, COUNT(*) n
   FROM fund_holding_bond WHERE report_period='2026Q3' GROUP BY b""")]
print(json.dumps(out, ensure_ascii=False, indent=2))