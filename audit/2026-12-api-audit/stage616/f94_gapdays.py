import json, sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
out = {}
for c in ("007616","021430","000402"):
    out[c] = [dict(r) for r in conn.execute(
        "SELECT nav_date, unit_nav, acc_nav, growth_pct, nav_source, substr(raw_sha256,1,8) AS sha8,"
        " date_evidence FROM fund_nav_daily WHERE fcode=? AND nav_date BETWEEN '2026-11-10' AND '2026-11-25'"
        " ORDER BY nav_date", (c,))]
# 全市场当日覆盖（判断是否该基金单独缺）
out['coverage'] = [dict(r) for r in conn.execute(
    "SELECT nav_date, COUNT(*) n FROM fund_nav_daily WHERE nav_date BETWEEN '2026-11-13' AND '2026-11-20'"
    " GROUP BY nav_date ORDER BY nav_date")]
print(json.dumps(out, ensure_ascii=False, default=str))