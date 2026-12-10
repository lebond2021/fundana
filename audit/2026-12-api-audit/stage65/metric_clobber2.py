import sqlite3, json
b = sqlite3.connect("file:/b/fundana.db?mode=ro", uri=True)
a = sqlite3.connect("file:/p/db/fundana.db?mode=ro", uri=True)
q = lambda c,s,*p: c.execute(s,p).fetchall()
out = {}
out["before_end_top"] = q(b,"SELECT end_date, COUNT(*) FROM fund_metric GROUP BY end_date ORDER BY 2 DESC LIMIT 6")
out["after_end_top"] = q(a,"SELECT end_date, COUNT(*) FROM fund_metric GROUP BY end_date ORDER BY 2 DESC LIMIT 6")
out["before_total"] = q(b,"SELECT COUNT(*), COUNT(DISTINCT fcode) FROM fund_metric")
out["after_total"] = q(a,"SELECT COUNT(*), COUNT(DISTINCT fcode) FROM fund_metric")
cols = [r[1] for r in q(a,"PRAGMA table_info(fund_metric_daily)")]
out["daily_cols"] = cols
if "as_of" in cols:
    out["daily_asof"] = q(a,"SELECT as_of, COUNT(*) FROM fund_metric_daily GROUP BY as_of ORDER BY 1 DESC LIMIT 4")
scols = [r[1] for r in q(a,"PRAGMA table_info(fund_metric_snapshot)")]
out["snapshot_cols"] = scols
if "as_of" in scols:
    out["snapshot_asof"] = q(a,"SELECT as_of, COUNT(*) FROM fund_metric_snapshot GROUP BY as_of ORDER BY 1 DESC LIMIT 4")
else:
    out["snapshot_rows"] = q(a,"SELECT COUNT(*) FROM fund_metric_snapshot")
# 12-08 前后对比
out["1208_before"] = q(b,"SELECT COUNT(*) FROM fund_metric WHERE end_date='2026-12-08'")
out["1208_after"] = q(a,"SELECT COUNT(*) FROM fund_metric WHERE end_date='2026-12-08'")
# 被事故改写的键里，事故前的 end_date 分布
out["clobbered_prev_end"] = q(a, """SELECT b.end_date, COUNT(*) FROM
   (SELECT fcode,period_days,formula_contract FROM fund_metric WHERE computed_at>='2026-12-09T21:30' AND computed_at<'2026-12-09T22:00' AND end_date='2026-12-04') k
   JOIN before_db b ON b.fcode=k.fcode AND b.period_days=k.period_days AND b.formula_contract=k.formula_contract
   GROUP BY b.end_date ORDER BY 2 DESC LIMIT 6""") if False else None
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
