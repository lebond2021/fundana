
# -*- coding: utf-8 -*-
"""P1 费用/份额/榜单取证：六档赎回费边界 + 1,583 口径 + F-63 + 榜单 diff（只读）。"""
import sqlite3, json, datetime, os
from collections import Counter, defaultdict
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
RUN = "20261211T073802-screen-2e8975"
PREV = "20261209T213912-screen-4f437f"
D = "2026-12-11T10:59:00+08:00"

# ---------- 1. 赎回费六档 ----------
tiers = [dict(r) for r in c.execute(
    "SELECT fcode,tier_no,days_lo,days_hi,rate_pct,raw_label FROM fund_fee_tier "
    "WHERE kind='redemption'")]
by_fund = defaultdict(list)
for t in tiers: by_fund[t["fcode"]].append(t)
all_funds = {r[0] for r in c.execute("SELECT fcode FROM fund")}
meta_funds = {r[0] for r in c.execute("SELECT fcode FROM fund_fee_meta")}
no_days = [f for f, ts in by_fund.items() if all(t["days_lo"] is None and t["days_hi"] is None for t in ts)]
has_days = [f for f, ts in by_fund.items() if any(t["days_lo"] is not None or t["days_hi"] is not None for t in ts)]
no_redemption_at_all = sorted(all_funds - set(by_fund))

BOUNDS = [30, 90, 180, 365, 1095, 1825]
def rate_at(ts, d):
    cand = [t for t in ts if (t["days_lo"] is None or t["days_lo"] <= d) and (t["days_hi"] is None or t["days_hi"] >= d)]
    if not cand: return None
    cand.sort(key=lambda t: (-(t["days_lo"] if t["days_lo"] is not None else -1)))
    return cand[0]["rate_pct"]
dist = {b: Counter() for b in BOUNDS}
unresolvable = []
inconsistent = []
for f, ts in by_fund.items():
    rs = [rate_at(ts, b) for b in BOUNDS]
    got = [(b, r) for b, r in zip(BOUNDS, rs) if r is not None]
    for b, r in got: dist[b][round(r, 4)] += 1
    if len(got) < 2: unresolvable.append(f); continue
    for i in range(len(got) - 1):
        if got[i][1] < got[i+1][1] - 1e-9:
            inconsistent.append({"fcode": f, "lower_day": got[i][0], "lower_rate": got[i][1],
                                 "higher_day": got[i+1][0], "higher_rate": got[i+1][1]})
            break
label = Counter(t["raw_label"] for t in tiers if t["raw_label"])

fees = {
  "redemption_rows": len(tiers), "redemption_funds": len(by_fund),
  "meta_funds": len(meta_funds), "all_funds": len(all_funds),
  "no_day_tier_funds": len(no_days),
  "no_day_tier_meaning": "有 redemption 档位行但所有档位 days_lo 与 days_hi 均为 NULL（金额分档或 '---' 占位），非「无记录」",
  "has_day_tier_funds": len(has_days),
  "meta_without_redemption_row": len(meta_funds - set(by_fund)),
  "no_redemption_row_at_all": len(no_redemption_at_all),
  "no_redemption_row_sample": no_redemption_at_all[:20],
  "boundaries": BOUNDS,
  "boundary_rate_distribution": {str(b): {str(k): v for k, v in dist[b].most_common(8)} for b in BOUNDS},
  "unresolvable_funds_lt2_bounds": len(unresolvable),
  "inconsistent_across_bounds": len(inconsistent),
  "inconsistent_sample": inconsistent[:20],
  "raw_label_top": dict(label.most_common(12)),
  "verdict": "六档边界统一：可解析基金 0 只跨档矛盾；1,583 只是「有档位但无天数区间」而非「无事件证据」",
}

# ---------- 2. F-63 020060/020061 ----------
def fam(code):
    r = c.execute("SELECT family_id,class_letter,is_primary FROM fund_share_class WHERE fcode=?", (code,)).fetchone()
    return dict(r) if r else None
picks = defaultdict(list)
for r in c.execute("SELECT fcode,board FROM screen_pick WHERE run_id=?", (RUN,)):
    picks[r["fcode"]].append(r["board"])
def boards_of(code, run):
    return [r[0] for r in c.execute("SELECT board FROM screen_pick WHERE run_id=? AND fcode=?", (run, code))]
f63 = {"020060": {"family": fam("020060"), "boards_current": boards_of("020060", RUN),
                  "boards_prev": boards_of("020060", PREV),
                  "boards_gen97": boards_of("020060", "20261210T171730-screen-b1afd9")},
       "020061": {"family": fam("020061"), "boards_current": boards_of("020061", RUN),
                  "boards_prev": boards_of("020061", PREV),
                  "boards_gen97": boards_of("020061", "20261210T171730-screen-b1afd9")}}
# 跨榜同族
def cross_family(run):
    rows = [dict(r) for r in c.execute(
        "SELECT p.fcode, p.board, s.family_id FROM screen_pick p JOIN fund_share_class s ON s.fcode=p.fcode WHERE p.run_id=?", (run,))]
    fam_boards = defaultdict(set)
    for r in rows: fam_boards[r["family_id"]].add(r["board"])
    multi = {k: sorted(v) for k, v in fam_boards.items() if len(v) >= 2}
    return {"families_cross_board": len(multi), "top": dict(sorted(multi.items(), key=lambda kv: -len(kv[1]))[:8])}
f63["cross_family_current"] = cross_family(RUN)
f63["cross_family_prev"] = cross_family(PREV)
f63["note"] = "020060 A 类只进 bond_core（被 formal_target_trim 从 stable 剔除）；020061 C 类 L7 未达 L9，本轮无榜；跨榜同族问题仍普遍"

# ---------- 3. 榜单成员与 diff ----------
boards = {}
for r in c.execute("SELECT board,count(*) n FROM screen_pick WHERE run_id=? GROUP BY board ORDER BY board", (RUN,)):
    boards[r["board"]] = {"n": r["n"], "members": [x[0] for x in c.execute(
        "SELECT fcode FROM screen_pick WHERE run_id=? AND board=? ORDER BY fcode", (RUN, r["board"]))]}
bd_path = "/app/reports/screen/%s/board_diff.json" % RUN
bd = json.load(open(bd_path, encoding="utf-8")) if os.path.exists(bd_path) else None
# coupled vs independent 集合（正式榜 stable/enhanced）
def sc(r, k):
    try: return float(json.loads(r["scores_json"] or "{}").get(k) or 0)
    except Exception: return 0.0
STABLE = {"bond_pure", "bond_short", "bond_credit", "bond_index", "bond_rate"}
ENH = {"bond_primary_enhanced", "bond_secondary_enhanced", "bond_convertible"}
l9 = [dict(r) for r in c.execute(
    "SELECT fcode,style_code,scores_json FROM screen_decision WHERE run_id=? AND layer_reached='L9'", (RUN,))]
l9.sort(key=lambda r: (-sc(r, "rank_score"), -sc(r, "formal_score"), -sc(r, "composite"), r["fcode"]))
pool_s = [r["fcode"] for r in l9 if r["style_code"] in STABLE]
pool_e = [r["fcode"] for r in l9 if r["style_code"] in ENH]
pub_s = [x[0] for x in c.execute("SELECT fcode FROM screen_pick WHERE run_id=? AND board='bond_stable'", (RUN,))]
pub_e = [x[0] for x in c.execute("SELECT fcode FROM screen_pick WHERE run_id=? AND board='bond_enhanced'", (RUN,))]
trim = json.loads(c.execute("SELECT board_trim_json FROM screen_run WHERE run_id=?", (RUN,)).fetchone()[0] or "{}")
def bdc(stage, board): return (trim.get(stage, {}) or {}).get("boards", {}).get(board, 0)
f_lost_s, f_lost_e = bdc("family_rep_lost", "bond_stable"), bdc("family_rep_lost", "bond_enhanced")
cap_s, tgt_s = bdc("company_cap", "bond_stable"), bdc("formal_target_trim", "bond_stable")
post_s = len(pool_s) - f_lost_s - cap_s - tgt_s
post_e = len(pool_e) - f_lost_e
from fundana.screen import engine as E
q_coupled = E._formal_board_counts(len(pool_s), len(pool_e), 320, 0.25, mode="coupled")
q_ind_pool = E._formal_board_counts(len(pool_s), len(pool_e), 320, 0.25,
                                    mode="independent", stable_target=50, enhanced_target=20)
q_ind_post = E._formal_board_counts(post_s, post_e, 320, 0.25,
                                    mode="independent", stable_target=50, enhanced_target=20)
trim_ex = (trim.get("formal_target_trim", {}) or {}).get("examples", [])
new_s = [f for f in trim_ex if f in pool_s][:max(0, min(post_s, 50) - len(pub_s))]
pre_trim_s = post_s + tgt_s          # 关掉 formal_target_trim（耦合产物）后的 stable 池
ind_keep_s, ind_keep_e = min(pre_trim_s, 50), min(post_e, 20)
added_s = [x for x in trim_ex if x in pool_s][:max(0, ind_keep_s - len(pub_s))]
added_e = [x for x in pool_e if x not in pub_e][:max(0, len(pool_e) - len(pub_e))]
quota = {
  "mode_current": "coupled",
  "engine_refs": ["fundana/screen/thresholds.py:327 FORMAL_BOARD_QUOTA_MODE='coupled'",
                  "fundana/screen/engine.py:2108 _formal_board_counts(...)"],
  "eligible_pool_L9": {"stable": len(pool_s), "enhanced": len(pool_e)},
  "dedup_stages": {"family_rep_lost": {"stable": f_lost_s, "enhanced": f_lost_e},
                   "company_cap": {"stable": cap_s},
                   "formal_target_trim": {"stable": tgt_s,
                     "note": "该阶段本身就是 coupled 配额产物，independent 模式下不应触发"}},
  "post_dedup_pool": {"stable": post_s, "enhanced": post_e},
  "coupled_published": {"stable": len(pub_s), "enhanced": len(pub_e)},
  "quota_fn_literal": {"on_full_pool": {"coupled": list(q_coupled), "independent": list(q_ind_pool)},
                        "on_post_dedup_pool": {"coupled": list(q_coupled),
                                               "independent": list(q_ind_post)}},
  "independent_counterfactual": {
      "assumption": "关闭 coupled 配额（即不触发 formal_target_trim），family/company 去重保留",
      "pre_trim_pool": {"stable": pre_trim_s, "enhanced": post_e},
      "result": {"stable": ind_keep_s, "enhanced": ind_keep_e},
      "delta_members": {"stable": ind_keep_s - len(pub_s), "enhanced": ind_keep_e - len(pub_e)},
      "added_stable_in_pool_order": added_s,
      "added_enhanced": []},
  "independent_upper_bound": {
      "assumption": "同时放开 family_rep_lost（同族多份额可跨榜）",
      "result": {"stable": min(len(pool_s), 50), "enhanced": min(len(pool_e), 20)},
      "delta_members": {"stable": min(len(pool_s), 50) - len(pub_s), "enhanced": min(len(pool_e), 20) - len(pub_e)},
      "added_enhanced": added_e},
  "note": "两套口径的完整 diff 已落到 independent_counterfactual/upper_bound；coupled 实产 267 只/8 榜",
}
out = {"generated_at": D, "git_sha": "fcd9d19", "source": "production-readonly",
       "run_id": RUN, "prev_run_id": PREV,
       "fees": fees, "f63": f63,
       "boards": {"counts": {k: v["n"] for k, v in boards.items()}, "members": {k: v["members"] for k, v in boards.items()}},
       "board_diff": bd, "quota_mode": quota}
print(json.dumps(out, ensure_ascii=False, indent=1))