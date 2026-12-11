
import json, sqlite3
from fundana.config import load_config
cfg = load_config()
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
as_of = "2026-12-10"
rows = conn.execute("""SELECT fcode, period_days, return_basis, basis_quality, total_return_pct,
  annual_dec, vol_dec, mdd_dec, sharpe, sortino, calmar_dec, dropped_obs, return_span_days
  FROM fund_metric_daily WHERE as_of=? AND period_days=365 ORDER BY fcode LIMIT 200""",(as_of,)).fetchall()
print(json.dumps({"n":len(rows),"sample":dict(rows[0]) if rows else None}, ensure_ascii=False))
print(conn.execute("SELECT COUNT(*) FROM fund_metric_daily WHERE as_of=?",(as_of,)).fetchone()[0])
print([r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'fund_corporate%'")])
