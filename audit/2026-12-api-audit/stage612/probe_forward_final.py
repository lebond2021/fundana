
# -*- coding: utf-8 -*-
"""P1 前瞻：matured 差异分解 + 30d 表现 + 60 交易日非重叠窗口（只读）。"""
import sqlite3, json, statistics as st, datetime
from collections import Counter, defaultdict
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row

# ---- 1. matured 分解 ----
by_cohort = [dict(r) for r in c.execute(
    "SELECT cohort_id, count(*) n, min(computed_at) t0, max(computed_at) t1 FROM forward_observation "
    "WHERE status='matured' GROUP BY cohort_id ORDER BY t0")]
coh = {r["cohort_id"]: dict(r) for r in c.execute("SELECT cohort_id,business_date,created_at FROM forward_cohort")}
matured_total = sum(r["n"] for r in by_cohort)
by_computed = [{"computed_at": r[0], "n": r[1]} for r in c.execute(
    "SELECT substr(computed_at,1,16), count(*) FROM forward_observation WHERE status='matured' GROUP BY 1 ORDER BY 1")]
status_h = [{"status": r[0], "horizon_days": r[1], "n": r[2]} for r in c.execute(
    "SELECT status,horizon_days,count(*) FROM forward_observation GROUP BY 1,2 ORDER BY 2,1")]
cohort_detail = [{"cohort_id": r["cohort_id"], "business_date": coh.get(r["cohort_id"], {}).get("business_date"),
                  "matured": r["n"], "computed_at": r["t0"][:16],
                  "members": c.execute("SELECT count(*) FROM forward_member WHERE cohort_id=?", (r["cohort_id"],)).fetchone()[0]}
                 for r in by_cohort]
not_ready_30 = [{"reason": r[0], "n": r[1]} for r in c.execute(
    "SELECT reason_code,count(*) FROM forward_observation WHERE status='not_ready' AND horizon_days=30 GROUP BY 1 ORDER BY 2 DESC")]
past_end = [{"reason": r[0], "n": r[1]} for r in c.execute(
    "SELECT reason_code,count(*) FROM forward_observation WHERE status='not_ready' AND horizon_days=30 "
    "AND end_date IS NOT NULL AND end_date<='2026-12-10' GROUP BY 1 ORDER BY 2 DESC")]

# ---- 2. 30d 表现 ----
rows = [dict(r) for r in c.execute(
    "SELECT cohort_id,fcode,total_return_pct,mdd_dec,n_obs,max_gap_days,start_lag_days,start_date,end_date "
    "FROM forward_observation WHERE status='matured' AND horizon_days=30")]
def stats(vals):
    if not vals: return {"n": 0}
    s = sorted(vals)
    def p(q): return round(s[max(0, min(len(s)-1, int(round(q*(len(s)-1)))))], 6)
    return {"n": len(s), "mean": round(st.fmean(s), 6), "median": round(st.median(s), 6),
            "p10": p(0.10), "p25": p(0.25), "p75": p(0.75), "p90": p(0.90),
            "worst": round(s[0], 6), "best": round(s[-1], 6)}
ret = [r["total_return_pct"] for r in rows if r["total_return_pct"] is not None]
mdd = [r["mdd_dec"] for r in rows if r["mdd_dec"] is not None]
nobs = [r["n_obs"] for r in rows if r["n_obs"] is not None]
lag = [r["start_lag_days"] for r in rows if r["start_lag_days"] is not None]
gap = [r["max_gap_days"] for r in rows if r["max_gap_days"] is not None]
neg = sum(1 for x in ret if x < 0)
perf = {"n_obs_rows": len(rows), "total_return_pct": stats(ret), "mdd_dec": stats(mdd),
        "mdd_pct_gt_1": sum(1 for x in mdd if x > 0.01), "mdd_pct_gt_5": sum(1 for x in mdd if x > 0.05),
        "negative_return_rows": neg, "negative_share": round(neg/len(ret), 4) if ret else None,
        "path": {"n_obs": stats(nobs), "start_lag_days": stats(lag), "max_gap_days": stats(gap),
                 "start_date_top": dict(Counter(r["start_date"] for r in rows).most_common(6)),
                 "end_date_top": dict(Counter(r["end_date"] for r in rows).most_common(6))},
        "fee_assumption": "total_return_pct 为区间净值原始收益，未扣申购费/赎回费/销售服务费；"
                          "现有 forward 链路无费率扣减参数，费用敏感性需在分析层用 fund_fee_meta "
                          "(redemption_1y_pct/redemption_3y_pct/mgr_fee_pct) 另行折算"}

# ---- 3. 60 交易日非重叠窗口 ----
dates = [r[0] for r in c.execute("SELECT DISTINCT nav_date FROM fund_nav_daily ORDER BY nav_date")]
win = []
i = len(dates) - 60
while i >= 0:
    s, e = dates[i], dates[i+59]
    per = [r[1] for r in c.execute(
        "SELECT fcode,count(*) FROM fund_nav_daily WHERE nav_date BETWEEN ? AND ? GROUP BY fcode", (s, e))]
    per.sort()
    win.append({"start": s, "end": e, "trading_days": 60,
                "funds_any_nav": len(per),
                "funds_ge48_rows": sum(1 for x in per if x >= 48),
                "median_rows_per_fund": st.median(per) if per else 0})
    i -= 60
win.reverse()
recent = [w for w in win if w["start"] >= "2024-01-01"]
windows = {"trading_days_available": len(dates), "first_date": dates[0], "last_date": dates[-1],
           "window_len": 60, "n_windows": len(win),
           "non_overlapping_windows": win,
           "recent_windows_2024plus": recent,
           "sample_3_windows": win[-3:],
           "support": "forward 现有基础设施按 publication 冻结 cohort + 固定 30/90/180/365 天 horizon 评估，"
                      "evaluate() 只认 horizon_days 枚举，没有任意窗口起点/长度参数；"
                      "要做 ≥3 个非重叠 60 交易日窗口需新增 window 评估器（可复用 _series/_observe 的 mdd/收益算法），"
                      "不能靠现有 cohort 直接产出"}
out = {"generated_at": "2026-12-11T10:59:00+08:00", "git_sha": "fcd9d19", "source": "production-readonly",
       "matured_diff": {"before": 24581, "before_source": "audit/2026-12-api-audit/stage610/daily_after_deploy.out:990 forward.refresh_skipped.already_matured（gen98，2026-12-10T23:12）",
                        "after": matured_total, "delta": 24581 - matured_total,
                        "before_semantics": "due_only 评估中被跳过的 (fcode,horizon=30) 已成熟对数量（计数器），非表行数",
                        "after_semantics": "forward_observation 中 status='matured' 的实际行数（仅 horizon 30）",
                        "by_cohort": cohort_detail, "by_computed_at": by_computed,
                        "status_by_horizon": status_h,
                        "not_ready_30_reasons": not_ready_30,
                        "not_ready_30_past_end": past_end,
                        "structural_note": "matured 行只有两个 computed_at 批次：2026-12-10T22:38 全量重评估写入 20,839 行（10 个 cohort），"
                                           "2026-12-11T07:43 新增 2,064 行（2026-11-11 cohort 的 30d 到期）。"
                                           "23:12 的计数器读数 24,581 比 22:38 批次多 3,742，说明当日 22:38→23:12 之间 matured 集合更大，"
                                           "之后部分行被改回 not_ready 或被同键覆盖；forward_observation 无历史行（is_revision 全 0、revision_of 全 NULL），"
                                           "1,678 的差额无法逐行归因——这本身是审计缺口（缺少状态变更留痕）",
                        "unattributable_residue": 24581 - matured_total,
                        "residue_hypotheses": [
                            "22:38 全量重评估把部分 cohort 的 30d 判为 matured，随后按更严格口径重判为 not_ready（覆盖写）",
                            "计数器统计的是 (fcode,horizon) 对，若同一 cohort 内 fcode 重复出现在 forward_member 会重复计数",
                            "同日三次发布（c5bc91/2704af/2e8975）各自建 cohort，旧同日 cohort 被新快照替代时 matured 集合随之变化"]},
       "perf_30d": perf,
       "windows_60d": windows}
print(json.dumps(out, ensure_ascii=False, indent=1))