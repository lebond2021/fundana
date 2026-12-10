import json
from fundana import db
from fundana.config import load_config
cfg = load_config(); conn = db.connect(cfg)
c = conn.cursor()
def rows(sql, *a):
    return [dict(r) for r in c.execute(sql, a).fetchall()]
print("span:", json.dumps(rows("SELECT COUNT(*) n, MIN(nav_date) a, MAX(nav_date) b FROM fund_nav_daily WHERE fcode='213907'"), ensure_ascii=False))
print("by_evidence:", json.dumps(rows("SELECT date_evidence, COUNT(*) n FROM fund_nav_daily WHERE fcode='213907' GROUP BY date_evidence"), ensure_ascii=False))
print("last5:", json.dumps(rows("SELECT nav_date, unit_nav, acc_nav, growth_pct, date_evidence FROM fund_nav_daily WHERE fcode='213907' ORDER BY nav_date DESC LIMIT 5"), ensure_ascii=False))
print("metric:", json.dumps(rows("SELECT period_days, end_date, n_obs, nav_sig FROM fund_metric WHERE fcode='213907' ORDER BY period_days"), ensure_ascii=False))
print("fusion:", json.dumps(rows("SELECT at, source, codes, inserted, conflicts, note FROM fusion_event ORDER BY at DESC LIMIT 4"), ensure_ascii=False))
