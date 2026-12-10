"""§六 生产净值污染只读取证（Stage 6.4）。

不看"有没有 12-09 幻影行"就完事——F-39 也可能把前一交易日的净值写成更早一日。
这里按"同一 raw 落到多个 nav_date"这个最硬的指纹，加上周末行、未来日期行、
以及 em_b1_prev 的落点分布来定位；再抽 em_b1 与 TX-03 的独立对比。
只读：file:...?mode=ro。
"""
import datetime
import json
import sqlite3

c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
q = lambda s, *a: [dict(r) for r in c.execute(s, a)]
out = {}

out["meta"] = {
    "db": "/app/var/db/fundana.db",
    "queried_at": datetime.datetime.now().isoformat(timespec="seconds"),
    "max_nav_date": q("SELECT MAX(nav_date) d FROM fund_nav_daily")[0]["d"],
    "min_nav_date": q("SELECT MIN(nav_date) d FROM fund_nav_daily")[0]["d"],
}

# 1) em_b1 / em_b1_prev 的总量与日期范围
out["em_sources"] = q(
    "SELECT nav_source, COUNT(*) rows, COUNT(DISTINCT fcode) funds,"
    " MIN(nav_date) first_date, MAX(nav_date) last_date,"
    " COUNT(DISTINCT raw_sha256) raws"
    " FROM fund_nav_daily WHERE nav_source IN ('em_b1','em_b1_prev')"
    " GROUP BY nav_source")

# 2) 同一 raw 落到多个 nav_date —— 标签错位最硬指纹（全量，不截断）
multi = q(
    "SELECT raw_sha256, COUNT(DISTINCT nav_date) nd, GROUP_CONCAT(DISTINCT nav_date) dates,"
    " COUNT(*) rows, COUNT(DISTINCT fcode) funds, MIN(nav_date) dmin, MAX(nav_date) dmax"
    " FROM fund_nav_daily WHERE raw_sha256 IS NOT NULL AND nav_source IN ('em_b1','em_b1_prev')"
    " GROUP BY raw_sha256 HAVING nd>1 ORDER BY nd DESC, rows DESC")
out["raw_multi_date"] = {"count": len(multi), "rows": multi[:60],
                         "rows_total": sum(m["rows"] for m in multi),
                         "funds_total": len({m["raw_sha256"] for m in multi})}

# 3) 未来日期行（> 2026-12-08，当前生产发布日）
out["future_rows"] = q(
    "SELECT nav_date, nav_source, COUNT(*) n FROM fund_nav_daily"
    " WHERE nav_date>'2026-12-08' GROUP BY nav_date, nav_source ORDER BY nav_date")

# 4) 周末行（2026-11-01 起，em 系）
rows = q("SELECT nav_date, nav_source, COUNT(*) n FROM fund_nav_daily"
         " WHERE nav_date>='2026-11-01' AND nav_source IN ('em_b1','em_b1_prev')"
         " GROUP BY nav_date, nav_source ORDER BY nav_date")
wk = [r for r in rows
      if datetime.date.fromisoformat(r["nav_date"]).weekday() >= 5]
out["weekend_rows"] = {"count_dates": len(wk), "rows": wk,
                       "row_total": sum(r["n"] for r in wk)}

# 5) em_b1_prev 落点（回补行应该只在最近若干交易日）
out["em_b1_prev_dates"] = q(
    "SELECT nav_date, COUNT(*) n FROM fund_nav_daily WHERE nav_source='em_b1_prev'"
    " GROUP BY nav_date ORDER BY nav_date DESC LIMIT 20")

# 6) 12-01 起每日来源分布
out["by_date_source"] = q(
    "SELECT nav_date, nav_source, COUNT(*) n FROM fund_nav_daily"
    " WHERE nav_date>='2026-12-01' GROUP BY nav_date, nav_source"
    " ORDER BY nav_date, nav_source")

# 7) 同一 raw 是否同时出现在 12-07 与 12-08（跨日共享原始响应）
out["raw_shared_1207_1208"] = q(
    "SELECT raw_sha256, GROUP_CONCAT(DISTINCT nav_date) dates, COUNT(*) n"
    " FROM fund_nav_daily WHERE nav_date IN ('2026-12-07','2026-12-08')"
    " AND nav_source='em_b1' GROUP BY raw_sha256 HAVING COUNT(DISTINCT nav_date)>1 LIMIT 20")

# 8) 修订记录
out["revisions_recent"] = q(
    "SELECT nav_date, source, COUNT(*) n FROM fund_nav_revision"
    " WHERE nav_date>='2026-11-25' GROUP BY nav_date, source ORDER BY nav_date")

# 9) 发布链：哪些 publication 用了哪些 nav_as_of
out["publications"] = q(
    "SELECT generation, publication_id, run_id, nav_as_of, metric_as_of, status, created_at"
    " FROM publication ORDER BY generation DESC LIMIT 10")

# 10) 受影响指标/榜单：最近两轮 run 的 formal 数
out["recent_screens"] = q(
    "SELECT run_id, business_date, nav_as_of, metric_as_of, universe_count,"
    " base_pass_count, formal_count, status FROM screen_run"
    " ORDER BY created_at DESC LIMIT 6")

print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
