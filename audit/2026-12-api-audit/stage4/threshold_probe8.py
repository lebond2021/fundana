
import sqlite3, json
from fundana import freshness
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
con.execute("PRAGMA query_only=ON")
def q(sql, p=()):
    return [dict(r) for r in con.execute(sql, p).fetchall()]
FC = "fundana-risk-2026.11.6"
print("== Q8g 历史日查询会拿到未来数据：365 天口径 end_date > as_of 的行数 ==")
for d in ("2026-11-20", "2026-11-27", "2026-12-01", "2026-12-04", "2026-12-07"):
    r = q("""SELECT ? AS as_of,
                    SUM(CASE WHEN end_date>? THEN 1 ELSE 0 END) AS ahead_rows,
                    SUM(CASE WHEN end_date<=? THEN 1 ELSE 0 END) AS ok_rows,
                    COUNT(*) AS total
             FROM fund_metric WHERE period_days=365 AND formula_contract=?""", (d, d, d, FC))[0]
    print(json.dumps(r, ensure_ascii=False))
print("\n== Q8h 同一基金在历史日看到的是哪一天 ==")
for r in q("""SELECT fcode, end_date, annual_dec, sharpe, computed_at FROM fund_metric
              WHERE period_days=365 AND formula_contract=? AND fcode IN ('000001','110011','003358')
              ORDER BY fcode""", (FC,)):
    print(json.dumps(r, ensure_ascii=False))
print("\n== Q8i 修正后 freshness.metric_coverage(as_of=2026-11-20) ==")
mc = freshness.metric_coverage(con, "2026-11-20", formula_contract=FC, types=None)
print(json.dumps({k: mc.get(k) for k in ("as_of","metric_as_of","metric_max_date","lookahead_rows","covered","missing","by_end_date","tolerance_days")}, ensure_ascii=False, default=str)[:1200])
print("\n== Q8j fund_metric_daily 里 as_of=2026-11-20 的快照是否独立可查 ==")
print(json.dumps(q("""SELECT as_of, period_days, COUNT(*) n, MIN(end_date) mn, MAX(end_date) mx
                      FROM (SELECT as_of, period_days FROM fund_metric_daily WHERE as_of='2026-11-20')
                      GROUP BY as_of, period_days"""), ensure_ascii=False))
print(json.dumps(q("""SELECT fcode, period_days, as_of, annual_dec, sharpe FROM fund_metric_daily
                      WHERE as_of='2026-11-20' AND period_days=365 AND fcode IN ('000001','110011','003358')"""), ensure_ascii=False))
