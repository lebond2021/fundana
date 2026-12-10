
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
con.execute("PRAGMA query_only=ON")
def q(sql, p=()):
    return [dict(r) for r in con.execute(sql, p).fetchall()]
print("== fund_metric_daily 覆盖的 period_days / 契约 ==")
for r in q("SELECT period_days, COUNT(*) n, COUNT(DISTINCT as_of) n_asof FROM fund_metric_daily GROUP BY period_days ORDER BY period_days"):
    print(json.dumps(r, ensure_ascii=False))
for r in q("SELECT formula_contract, COUNT(*) n FROM fund_metric_daily GROUP BY formula_contract"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== 索引 ==")
print(q("PRAGMA index_list(fund_metric_daily)"))
print("\n== 同基金同 as_of 是否有 end_date 之外的日期列（无） ==")
print([r["name"] for r in q("PRAGMA table_info(fund_metric_daily)")])
print("\n== 11-20 快照抽样 ==")
for r in q("SELECT fcode, period_days, as_of, annual_dec, sharpe, computed_at FROM fund_metric_daily WHERE as_of='2026-11-20' AND period_days=365 LIMIT 3"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== 快照与 live 值差异（同基金 365） ==")
for r in q("""SELECT d.fcode, d.as_of, d.annual_dec AS snap_annual, m.annual_dec AS live_annual, m.end_date AS live_end
              FROM fund_metric_daily d JOIN fund_metric m
                ON m.fcode=d.fcode AND m.period_days=d.period_days AND m.formula_contract=d.formula_contract
              WHERE d.as_of='2026-11-20' AND d.period_days=365 AND d.formula_contract='fundana-risk-2026.11.6'
              LIMIT 3"""):
    print(json.dumps(r, ensure_ascii=False))
