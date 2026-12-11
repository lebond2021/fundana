import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cols = [r[1] for r in conn.execute("PRAGMA table_info(fund_metric_daily)")]
print("COLS", json.dumps(cols, ensure_ascii=False))
rows = [dict(r) for r in conn.execute(
 "SELECT * FROM fund_metric_daily WHERE fcode IN ('472007','013492','011961') AND period_days=365")]
for r in rows:
    keep = {k: r[k] for k in ("fcode","period_days","annual_dec","vol_dec","mdd_dec","sharpe","raw_sharpe","sortino","raw_sortino","calmar_dec","rf_used","mar_used","risk_free_rate") if k in r}
    print(json.dumps(keep, ensure_ascii=False, default=str))
