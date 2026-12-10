"""Stage 6.9 §8.1/§8.2/§8.3：风险分类、份额关系、基本面数据覆盖（只读）。"""
import json
import sqlite3

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row

def q(sql, *a):
    return [dict(r) for r in conn.execute(sql, a)]

def cols(t):
    return [r["name"] for r in conn.execute("PRAGMA table_info(%s)" % t)]

out = {}
out["cols"] = {t: cols(t) for t in ("fund_style", "fund_share_class", "fund_profile",
                                    "fund_scale_history", "fund_fee_schedule",
                                    "fund_manager_tenure", "fund_holding_bond",
                                    "fund_holding_policy", "fund_quality_metric")}

AS_OF = "2026-12-09"
out["style_dist"] = q("SELECT style_code, COUNT(*) n FROM fund_style GROUP BY style_code"
                      " ORDER BY n DESC")
out["type_dist"] = q("SELECT type_text, COUNT(*) n FROM fund GROUP BY type_text"
                     " ORDER BY n DESC LIMIT 25")
out["metric_by_style"] = q("""
  SELECT s.style_code, COUNT(*) n,
         SUM(CASE WHEN m.annual_dec IS NOT NULL THEN 1 ELSE 0 END) with_annual,
         ROUND(AVG(m.annual_dec),4) avg_annual,
         ROUND(AVG(m.vol_dec),4) avg_vol,
         ROUND(AVG(m.mdd_dec),4) avg_mdd,
         ROUND(AVG(m.sharpe),3) avg_sharpe
    FROM fund_style s
    LEFT JOIN fund_metric_daily m
      ON m.fcode=s.fcode AND m.as_of=? AND m.period_days=365
   GROUP BY s.style_code ORDER BY n DESC""", AS_OF)
out["style_cols_sample"] = q("SELECT * FROM fund_style LIMIT 2")
# 份额
out["share_sample"] = q("SELECT * FROM fund_share_class LIMIT 3")
out["share_multi"] = q("""
  SELECT n_share, COUNT(*) n FROM (
    SELECT family_id, COUNT(*) n_share FROM fund_share_class
     WHERE family_id IS NOT NULL GROUP BY family_id) GROUP BY n_share ORDER BY n_share""")
out["family_dist"] = q("SELECT COUNT(DISTINCT family_id) fams, COUNT(*) rows FROM fund_family")
# 基本面覆盖
def cover(table, code_col="fcode", where=""):
    total = conn.execute("SELECT COUNT(DISTINCT %s) FROM %s %s" % (code_col, table, where)).fetchone()[0]
    return total

out["coverage"] = {
    "fund_total": conn.execute("SELECT COUNT(*) FROM fund").fetchone()[0],
    "scale_history_funds": cover("fund_scale_history"),
    "scale_history_latest": q("SELECT MAX(report_period) latest, COUNT(*) n FROM fund_scale_history"),
    "fee_schedule_funds": cover("fund_fee_schedule"),
    "manager_tenure_funds": cover("fund_manager_tenure"),
    "holding_bond_funds": cover("fund_holding_bond"),
    "holding_policy_funds": cover("fund_holding_policy"),
    "profile_funds": cover("fund_profile"),
}
out["holding_period"] = q("SELECT report_period, COUNT(*) n FROM fund_holding_bond"
                          " GROUP BY report_period ORDER BY report_period DESC LIMIT 6")
out["holding_period_policy"] = q("SELECT lockup_type, COUNT(*) n FROM fund_holding_policy"
                                 " GROUP BY lockup_type ORDER BY n DESC LIMIT 8")
out["scale_period"] = q("SELECT report_period, COUNT(*) n FROM fund_scale_history"
                        " GROUP BY report_period ORDER BY report_period DESC LIMIT 5")
out["fee_sample"] = q("SELECT * FROM fund_fee_schedule LIMIT 3")
out["manager_sample"] = q("SELECT * FROM fund_manager_tenure LIMIT 3")
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
