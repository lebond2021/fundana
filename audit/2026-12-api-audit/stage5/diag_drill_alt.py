"""诊断 drill：回放后这 3,136 条 soft 为什么没被 alt_hits 命中。"""
import json, sqlite3, sys
conn = sqlite3.connect(sys.argv[1])
conn.row_factory = sqlite3.Row
BD = "2026-12-08"
out = {}
q = lambda s, *a: [dict(r) for r in conn.execute(s, a).fetchall()]
out["drill_nav_max"] = q("SELECT MAX(nav_date) m, COUNT(*) n FROM fund_nav_daily")[0]
out["drill_cross_dates"] = q("SELECT business_date, COUNT(*) n, COUNT(DISTINCT batch_id) b FROM nav_cross_check GROUP BY 1 ORDER BY 1 DESC LIMIT 6")
out["replay_rowcount"] = q("SELECT batch_id, status, COUNT(*) n FROM nav_cross_check WHERE business_date=? AND field='unit_nav' GROUP BY 1,2 ORDER BY 3 DESC", BD)
out["snapshot_rows"] = q("SELECT COUNT(*) n, COUNT(DISTINCT code) c, SUM(unit_nav IS NULL) nulls FROM src_snapshot_status WHERE business_date=?", BD)[0]
# soft 行现在是否有"另一交易日同值"命中
out["soft_with_alt_now"] = q("""
 SELECT COUNT(*) n,
        SUM(CASE WHEN EXISTS (SELECT 1 FROM fund_nav_daily x WHERE x.fcode=c.fcode
              AND x.unit_nav=c.value_a AND x.nav_date<>c.date_a) THEN 1 ELSE 0 END) hit
 FROM nav_cross_check c
 WHERE c.business_date=? AND c.field='unit_nav' AND c.status='soft'""", BD)
out["sample_000003"] = q("SELECT nav_date, unit_nav FROM fund_nav_daily WHERE fcode='000003' AND nav_date>='2026-11-25' ORDER BY nav_date")
out["sample_000003_cross"] = q("SELECT status, date_class, value_a, value_b, date_a FROM nav_cross_check WHERE business_date=? AND fcode='000003' AND field='unit_nav'", BD)
out["nav_1207_count"] = q("SELECT COUNT(*) n FROM fund_nav_daily WHERE nav_date='2026-12-07'")[0]
print(json.dumps(out, ensure_ascii=False, indent=1))
