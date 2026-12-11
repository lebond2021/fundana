
# -*- coding: utf-8 -*-
"""P0 生命周期取证：A(2027-01-07 悬崖) 与 B1/B2/B3 的交集 + 到期分母敏感性（只读）。"""
import json, sqlite3, datetime
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
CTX = 'fa94fec445ca93e832e239f00a77bf48'
fund = {r["fcode"]: dict(r) for r in c.execute("SELECT fcode,name,first_seen_date,estab_date,company_name FROM fund")}
scope = {r["fcode"]: dict(r) for r in c.execute(
    "SELECT fcode,included,reason,pool,estab_date,first_nav_date,last_nav_date,nav_on_date,"
    "lifecycle_state,disclosure_expected FROM universe_scope_v2 WHERE context_id=?", (CTX,))}
lc = {r["fcode"]: dict(r) for r in c.execute("SELECT * FROM fund_lifecycle_state")}

def name_t(f): return (fund.get(f, {}).get("name") or "").rstrip().endswith("T")
A = {f for f, v in fund.items() if v.get("first_seen_date") == "2026-12-08"}
A_T = {f for f in A if name_t(f)}
B1 = {f for f, v in scope.items() if v["pool"] == "unknown" and fund.get(f, {}).get("first_seen_date") == "2026-12-08"}
B2 = {f for f, v in scope.items() if v["pool"] == "unknown"}
B3 = {f for f, v in scope.items() if v.get("last_nav_date") in (None, "")}

def states(S):
    from collections import Counter
    return {
        "n": len(S),
        "lifecycle_state": dict(Counter((lc.get(f) or {}).get("lifecycle_state") for f in S)),
        "disclosure_state": dict(Counter((lc.get(f) or {}).get("disclosure_state") for f in S)),
        "availability_state": dict(Counter((lc.get(f) or {}).get("availability_state") for f in S)),
        "pool": dict(Counter(scope.get(f, {}).get("pool") for f in S)),
        "nav_on_date": sum(1 for f in S if scope.get(f, {}).get("nav_on_date")),
        "estab_date_null": sum(1 for f in S if not scope.get(f, {}).get("estab_date")),
        "name_T": sum(1 for f in S if name_t(f)),
    }

# 由 fund_lifecycle_state 字段反推 2027-01-07 承诺日（first_seen 2026-12-08 + 30 天宽限）
grace = {f: "2027-01-07" for f in A}
out = {
 "generated_at": datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
 "git_sha": "fcd9d19", "source": "production-readonly",
 "context_id": CTX,
 "definitions": {
   "A": "first_seen_date=2026-12-08 的全库基金（30 天宽限 → 承诺日 2027-01-07）",
   "A_T": "A 中名称以 T（份额类别后缀）结尾者",
   "B1": "pool=unknown 且 first_seen_date=2026-12-08（12-08 批次无净值）",
   "B2": "pool=unknown（unknown_lifecycle 全量）",
   "B3": "universe_scope_v2.last_nav_date 为空（无净值序列）",
   "note": "fund_lifecycle_state 无承诺日字段；estab_date 在 unknown 池全为 NULL，成立日推算路线得 0，故 A 只能由 first_seen+宽限定义",
 },
 "counts": {"A": len(A), "A_T": len(A_T), "B1": len(B1), "B2": len(B2), "B3": len(B3),
            "A_inter_B1": len(A & B1), "A_inter_B2": len(A & B2), "A_inter_B3": len(A & B3),
            "A_minus_B2": len(A - B2), "A_T_inter_B2": len(A_T & B2),
            "A_T_inter_B3": len(A_T & B3), "B1_inter_B3": len(B1 & B3)},
 "states": {"A": states(A), "B1": states(B1), "B2": states(B2), "B3": states(B3),
            "A_minus_B2": states(A - B2)},
 "A_minus_B2_sample": sorted(A - B2)[:40],
 "A_sample": sorted(A)[:20],
}
# 到期分母敏感性（用 coverage_policy 的 by_class 数字推算，不重跑 coverage）
def sens(num, den, exclude, include):
    return {"baseline": {"num": num, "den": den, "pct": round(100.0*num/den, 2)},
            "exclude_from_due_den": {"exclude": exclude, "den": den-exclude,
                                     "pct": round(100.0*num/(den-exclude), 2)},
            "include_into_due_den": {"include": include, "den": den+include,
                                     "pct": round(100.0*num/(den+include), 2)}}
out["due_coverage_sensitivity"] = {
  "gen100_2026_12_10": sens(7720, 7932, 221, 221),
  "gen100_2026_12_10_task_224": sens(7720, 7932, 224, 224),
  "gen99_2026_12_09": sens(7719, 7932, 221, 221),
  "gen100_include_314": sens(7720, 7932, 0, 314),
  "formula": "到期覆盖率 = verified_due_covered / due_universe_size；due_universe_size=7932=daily7818+irregular26+unknown_schedule83+weekly5；lifecycle_pending 360 的 due=0 不计入分母",
  "threshold": 0.97,
}
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
