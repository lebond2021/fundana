"""诊断：12-08 的 3,136 条 soft 行到底是不是日期错位（只读生产库）。"""
import json, sqlite3, sys
conn = sqlite3.connect("file:%s?mode=ro" % sys.argv[1], uri=True)
conn.row_factory = sqlite3.Row
BD = "2026-12-08"
out = {}
q = lambda s, *a: [dict(r) for r in conn.execute(s, a).fetchall()]

out["soft_total"] = q("SELECT COUNT(*) n FROM nav_cross_check WHERE business_date=? AND field='unit_nav' AND status='soft'", BD)[0]["n"]
out["soft_with_date_a_1204"] = q("SELECT COUNT(*) n FROM nav_cross_check WHERE business_date=? AND field='unit_nav' AND status='soft' AND date_a='2026-12-04'", BD)[0]["n"]
# soft 行的 value_a 与库内同基金 12-07 净值的差
out["soft_vs_nav_1207"] = q("""
 SELECT COUNT(*) n,
        SUM(CASE WHEN n7.unit_nav IS NULL THEN 1 ELSE 0 END) AS no_1207,
        SUM(CASE WHEN n7.unit_nav = c.value_a THEN 1 ELSE 0 END) AS exact_eq,
        SUM(CASE WHEN n7.unit_nav IS NOT NULL AND ABS(n7.unit_nav - c.value_a) <= 0.0000001 THEN 1 ELSE 0 END) AS within_1e7,
        SUM(CASE WHEN n7.unit_nav IS NOT NULL AND n7.unit_nav <> c.value_a THEN 1 ELSE 0 END) AS differs
 FROM nav_cross_check c LEFT JOIN fund_nav_daily n7
   ON n7.fcode=c.fcode AND n7.nav_date='2026-12-07'
 WHERE c.business_date=? AND c.field='unit_nav' AND c.status='soft'""", BD)
# soft 行的 value_a 与库内 12-04 净值的差（同日口径）
out["soft_vs_nav_1204"] = q("""
 SELECT COUNT(*) n,
        SUM(CASE WHEN n4.unit_nav = c.value_a THEN 1 ELSE 0 END) AS exact_eq,
        MIN(ABS(n4.unit_nav - c.value_a)) AS min_abs, MAX(ABS(n4.unit_nav - c.value_a)) AS max_abs
 FROM nav_cross_check c JOIN fund_nav_daily n4
   ON n4.fcode=c.fcode AND n4.nav_date='2026-12-04'
 WHERE c.business_date=? AND c.field='unit_nav' AND c.status='soft'""", BD)
out["soft_value_a_eq_any_other_date"] = q("""
 SELECT COUNT(*) n FROM nav_cross_check c
 WHERE c.business_date=? AND c.field='unit_nav' AND c.status='soft'
   AND EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=c.fcode AND n.unit_nav=c.value_a
               AND n.nav_date <> c.date_a)""", BD)
out["sample"] = q("""SELECT c.fcode, c.value_a, c.value_b, c.delta_abs, c.delta_rel, c.date_a, c.date_b,
       n7.unit_nav AS nav_1207, n4.unit_nav AS nav_1204
 FROM nav_cross_check c
 LEFT JOIN fund_nav_daily n7 ON n7.fcode=c.fcode AND n7.nav_date='2026-12-07'
 LEFT JOIN fund_nav_daily n4 ON n4.fcode=c.fcode AND n4.nav_date='2026-12-04'
 WHERE c.business_date=? AND c.field='unit_nav' AND c.status='soft' LIMIT 8""", BD)
print(json.dumps(out, ensure_ascii=False, indent=1))
