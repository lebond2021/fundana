"""F-103 探针 6：主取证（只读）。

产出：stdout JSON（本地重定向为 f103_raw.json）。
集合口径全部来自仓库代码：
  universe.build_pools + coverage_policy.classify_funds/summarize
  navcadence.classify（schedule_class / grace / new_fund 阈值）
不写库、不建表、不改任何状态。
"""
from __future__ import annotations
import json, sqlite3, math
from datetime import date, timedelta
from fundana import config as cfgmod, universe, coverage_policy, navcadence, cn_calendar

DB = "file:/app/var/db/fundana.db?mode=ro"
BD = "2026-12-11"
ASOF = "2026-12-11"
DUE_MIN = coverage_policy.DUE_MIN          # 0.97
GRACE = navcadence.DEFAULT_GRACE_DAYS      # 90
NEW_FUND = navcadence.DEFAULT_NEW_FUND_DAYS  # 30
ESTAB_RISK = coverage_policy.DUE_RISK_ESTAB_DAYS  # 30

con = sqlite3.connect(DB, uri=True)
con.row_factory = sqlite3.Row
cfg = cfgmod.load_config()

def q(sql, *p):
    return [dict(r) for r in con.execute(sql, p).fetchall()]

def d(s):
    return date.fromisoformat(str(s)[:10]) if s else None

out = {"meta": {
    "defect": "F-103", "business_date": BD, "as_of": ASOF,
    "db_uri": DB, "generated_at_local": None,
    "grace_days": GRACE, "new_fund_days": NEW_FUND,
    "due_min": DUE_MIN, "estab_risk_days": ESTAB_RISK,
    "image": "fundana:1.0.28",
}}

pools = universe.build_pools(con, cfg, BD, None)
rows = coverage_policy.classify_funds(con, cfg, BD, as_of=ASOF, pools=pools)
summ = coverage_policy.summarize(rows, BD, ASOF, params={"probe": "f103"})
rowmap = {r["fcode"]: r for r in rows}

# ── 1. 集合定义 ───────────────────────────────────────────────
due_codes = [r["fcode"] for r in rows if r["in_pool"] and r["due"]]
pool_codes = [r["fcode"] for r in rows if r["in_pool"]]
noseries_pool = [r["fcode"] for r in rows
                 if r["in_pool"] and int(r["obs"] or 0) == 0 and not r["last_nav_date"]]
future = [r["fcode"] for r in rows
          if str(r["estab_date"] or "") > BD]           # 未来成立日（含已核验）
future_unverified = [c for c in future
                     if not universe._estab_verified(rowmap[c])]
# 251 = 池内 no_series 中"尚未进入到期分母"的两类：宽限内 + 新发现
n251 = [c for c in noseries_pool
        if rowmap[c]["pool_reason"] in ("grace_new_fund", "unknown_lifecycle")
        and rowmap[c]["schedule_class"] == navcadence.LIFECYCLE_PENDING
        and c not in future_unverified]
# 另两类已在到期分母里（no_nav_never / insufficient_history）
noseries_in_due = [c for c in noseries_pool if c not in n251 and c not in future_unverified]

out["sets"] = {
    "pool_size": len(pool_codes),
    "due_size": len(due_codes),
    "noseries_in_pool": len(noseries_pool),
    "noseries_251": len(n251),
    "noseries_251_members": sorted(n251),
    "future_estab_all": len(future),
    "future_estab_unverified": len(future_unverified),
    "future_estab_members": sorted(future_unverified),
    "noseries_already_due": len(noseries_in_due),
    "noseries_already_due_members": sorted(noseries_in_due),
    "intersection_251_future": sorted(set(n251) & set(future_unverified)),
    "union_251_future": sorted(set(n251) | set(future_unverified)),
}
S251, S24 = set(n251), set(future_unverified)
out["sets"]["intersection_size"] = len(S251 & S24)
out["sets"]["union_size"] = len(S251 | S24)
out["sets"]["only_251"] = len(S251 - S24)
out["sets"]["only_24"] = len(S24 - S251)
out["sets"]["noseries_full_union_size"] = len(set(noseries_pool) | S24)

# 分解表：池内 no_series 按 (pool_reason, schedule_class)
breakdown = {}
for c in noseries_pool:
    r = rowmap[c]
    k = "%s|%s|%s" % (r["pool"], r["pool_reason"], r["schedule_class"])
    breakdown.setdefault(k, []).append(c)
out["noseries_breakdown"] = [
    {"key": k, "n": len(v), "in_251": len([x for x in v if x in S251]),
     "in_24": len([x for x in v if x in S24])}
    for k, v in sorted(breakdown.items(), key=lambda kv: -len(kv[1]))]

# ── 2. 逐只明细 ───────────────────────────────────────────────
codes = sorted(S251 | S24)
ph = ",".join("?" * len(codes))
funds = {r["fcode"]: r for r in q("SELECT fcode,name,type_text,type_group,estab_date,"
                                  "estab_source,estab_verified_at,fund_status,first_seen_date,"
                                  "last_seen_date,identity_status FROM fund WHERE fcode IN (%s)" % ph, *codes)}
jbgk = {}
for r in q("SELECT code,estab_date,business_date,observed_at,raw_sha256,asset_scale FROM src_jbgk_profile "
           "WHERE code IN (%s) ORDER BY business_date" % ph, *codes):
    jbgk[r["code"]] = r          # 取最后一条（business_date 升序遍历）
states = {r["fcode"]: r for r in q("SELECT fcode,lifecycle_state,disclosure_state,availability_state,"
                                   "estab_date,evidence,checked_at FROM fund_lifecycle_state "
                                   "WHERE fcode IN (%s)" % ph, *codes)}
navcnt = {r["fcode"]: r["n"] for r in q("SELECT fcode,COUNT(*) n FROM fund_nav_daily "
                                        "WHERE fcode IN (%s) GROUP BY fcode" % ph, *codes)}
fam = {r["fcode"]: r["family_id"] for r in q("SELECT fcode,family_id FROM fund_share_class "
                                             "WHERE fcode IN (%s)" % ph, *codes)}
famsize, famnav = {}, {}
for f, fid in fam.items():
    if fid not in famsize:
        famsize[fid] = con.execute("SELECT COUNT(*) FROM fund_share_class WHERE family_id=?", (fid,)).fetchone()[0]
        famnav[fid] = con.execute(
            "SELECT COUNT(*) FROM fund_share_class s JOIN fund_nav_daily n ON n.fcode=s.fcode "
            "WHERE s.family_id=? AND n.nav_date=?", (fid, ASOF)).fetchone()[0]
raw_jbgk = {r["sha256"] for r in q("SELECT sha256 FROM raw_object")}
lc = {r["fcode"]: r for r in q("SELECT fcode,status,effective_date,source FROM fund_lifecycle "
                               "WHERE fcode IN (%s)" % ph, *codes)}

def verifiability(code):
    """可核实状态：verified / vendor_declared / unverifiable + 原因码。"""
    f = funds.get(code) or {}
    j = jbgk.get(code)
    est = f.get("estab_date")
    verified = bool(str(f.get("estab_verified_at") or "").strip()) or \
        str(f.get("estab_source") or "").split(":", 1)[0].lower() in ("official", "announcement", "verified")
    if verified:
        return "verified", "ESTAB_OFFICIAL_EVIDENCE", j
    if not est:
        return "unverifiable", "NO_ESTAB_DATE_ANY_SOURCE", j
    if j and j.get("estab_date") and j["estab_date"] != est:
        return "vendor_declared", "VENDOR_SOURCE_CONFLICT", j
    if j and j.get("estab_date") == est:
        return "vendor_declared", "ESTAB_ONLY_VENDOR_JBGK", j
    return "vendor_declared", "ESTAB_NO_TRACEABLE_SOURCE", j

def detail(code):
    r = rowmap[code]
    f = funds.get(code) or {}
    st = states.get(code) or {}
    est = f.get("estab_date")
    seen = f.get("first_seen_date") or r.get("first_seen_date")
    status, reason, j = verifiability(code)
    # 到期日：按仓库自身阈值，不放宽
    due_after, due_rule = None, None
    if code in S24:
        due_after, due_rule = est, "estab_date(未来日，保守已计入分母)"
    elif r["pool_reason"] == "grace_new_fund" and est:
        due_after = (d(est) + timedelta(days=GRACE + 1)).isoformat()
        due_rule = "estab+grace_days+1 = estab+91"
    elif r["pool_reason"] == "unknown_lifecycle" and seen:
        due_after = (d(seen) + timedelta(days=NEW_FUND + 1)).isoformat()
        due_rule = "first_seen+new_fund_days+1 = first_seen+31"
    elif r["due"]:
        due_after, due_rule = None, "已在到期分母（reason=%s）" % r["pool_reason"]
    fid = fam.get(code)
    return {
        "fcode": code, "name": f.get("name"), "type_text": f.get("type_text"),
        "fund_status": f.get("fund_status"),
        "estab_date": est, "estab_source": f.get("estab_source"),
        "estab_verified_at": f.get("estab_verified_at"),
        "estab_jbgk": (j or {}).get("estab_date"),
        "estab_jbgk_business_date": (j or {}).get("business_date"),
        "estab_jbgk_sha256": (j or {}).get("raw_sha256"),
        "estab_jbgk_asset_scale": (j or {}).get("asset_scale"),
        "first_seen_date": seen,
        "nav_rows": navcnt.get(code, 0),
        "obs_window": int(r["obs"] or 0),
        "last_nav_date": r["last_nav_date"],
        "pool": r["pool"], "pool_reason": r["pool_reason"],
        "schedule_class": r["schedule_class"], "schedule_reason": r["schedule_reason"],
        "due": bool(r["due"]), "due_basis": r["due_basis"],
        "in_pool": bool(r["in_pool"]),
        "coverage_missing_type": "NO_VENDOR_NAV_SERIES" if navcnt.get(code, 0) == 0 else "PARTIAL",
        "availability_state": st.get("availability_state"),
        "lifecycle_state": st.get("lifecycle_state"),
        "due_after": due_after, "due_rule": due_rule,
        "family_id": fid, "family_size": famsize.get(fid), "family_nav_on_asof": famnav.get(fid),
        "fund_lifecycle": lc.get(code),
        "verifiable": status, "verifiable_reason": reason,
        "estab_is_trading_day": (cn_calendar.is_trading_day(d(est)) if est else None),
        "estab_weekday": (d(est).strftime("%a") if est else None),
    }

out["funds_251"] = [detail(c) for c in sorted(S251)]
out["future_24"] = [detail(c) for c in sorted(S24)]

# ── 3. 压力测试（固定条件）────────────────────────────────────
base_den, base_num = len(due_codes), summ["verified_due_covered"]
full_den = summ["full_universe_size"]
full_num = summ["exact_date_coverage"]["num"]

def scen(label, den, num):
    need = math.ceil(round(den * DUE_MIN, 6))
    return {"label": label, "den": den, "num": num,
            "pct": round(100.0 * num / den, 4),
            "need_num_for_97": need, "shortfall": need - num,
            "pass": num * 100 >= 97 * den}

verified251 = [c for c in S251 if detail(c)["verifiable"] == "verified"]
out["scenarios"] = [
    scen("a. 251 只全部转入到期义务（分子不变）", base_den + len(S251), base_num),
    scen("b. 251 中未验证者转入到期义务（已验证者仍留在 grace）",
         base_den + len([c for c in S251 if c not in set(verified251)]), base_num),
    scen("c. 24 只未来成立日记录回补进 full 分母（full 线，分子 8348）",
         full_den, full_num),
]
out["scenarios_meta"] = {
    "note": "固定条件压力，不是预测；分子一律取冻结复算的当日覆盖数，不假设任何补数。",
    "base_due": {"num": base_num, "den": base_den,
                 "pct": round(100.0 * base_num / base_den, 4),
                 "shortfall": math.ceil(round(base_den * DUE_MIN, 6)) - base_num},
    "base_full": {"num": full_num, "den": full_den, "pct": round(100.0 * full_num / full_den, 4),
                  "need": math.ceil(round(full_den * DUE_MIN, 6))},
    "verified_in_251": len(verified251),
    "frozen_publication_full": {"num": full_num, "den": 8718,
                                "pct": round(100.0 * full_num / 8718, 4)},
}

out["future_histogram"] = {}
for c in S24:
    k = str(detail(c)["estab_date"])
    out["future_histogram"][k] = out["future_histogram"].get(k, 0) + 1

out["sql"] = {
    "no_series_pool_members": "SELECT f.fcode FROM fund f WHERE NOT EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)",
    "future_estab": "SELECT fcode,estab_date,first_seen_date FROM fund WHERE estab_date > '2026-12-11' ORDER BY estab_date,fcode",
    "no_estab": "SELECT COUNT(*) FROM fund WHERE COALESCE(estab_date,'')=''",
    "estab_verified": "SELECT COUNT(*) FROM fund WHERE COALESCE(estab_verified_at,'')<>'' OR COALESCE(estab_source,'')<>''",
    "nav_rows_for_codes": "SELECT fcode,COUNT(*) FROM fund_nav_daily WHERE fcode IN (...) GROUP BY fcode",
    "jbgk_estab": "SELECT code,estab_date,business_date,raw_sha256 FROM src_jbgk_profile WHERE code IN (...) ORDER BY business_date",
    "lifecycle_state": "SELECT fcode,lifecycle_state,disclosure_state,availability_state,estab_date,evidence FROM fund_lifecycle_state WHERE fcode IN (...)",
    "raw_announcement_lookup": "SELECT sha256,url,fetched_at FROM raw_object WHERE url LIKE '%announce%' OR url LIKE '%notice%' OR url LIKE '%eid.csrc%'",
    "family_nav": "SELECT COUNT(*) FROM fund_share_class s JOIN fund_nav_daily n ON n.fcode=s.fcode WHERE s.family_id=? AND n.nav_date='2026-12-11'",
}

# ── 4. 可核实性分布 ───────────────────────────────────────────
def dist(lst):
    o = {"verified": 0, "vendor_declared": 0, "unverifiable": 0}
    for c in lst:
        o[detail(c)["verifiable"]] += 1
    return o

out["verifiability"] = {
    "set_251": dist(S251),
    "set_24": dist(S24),
    "set_union_275": dist(S251 | S24),
    "reasons_251": {},
}
for c in S251:
    k = detail(c)["verifiable_reason"]
    out["verifiability"]["reasons_251"][k] = out["verifiability"]["reasons_251"].get(k, 0) + 1
out["verifiability"]["reasons_24"] = {}
for c in S24:
    k = detail(c)["verifiable_reason"]
    out["verifiability"]["reasons_24"][k] = out["verifiability"]["reasons_24"].get(k, 0) + 1

# ── 5. 优先推进清单（最多 40）────────────────────────────────
cand = []
for c in sorted(S251 | S24):
    r = rowmap[c]
    dd = detail(c)
    score, act = 0, []
    if c in S24:
        score += 50
        act.append("按基金代码检索 CSRC EID 基金公告（成立公告/份额发售公告），核对 2026-12-15/12-21/12-31/2027-01-01 是否真实成立日")
        act.append("若公告缺失：把 estab_date 判为占位值，保持 unknown_lifecycle 保守计入，不得据未来日移出分母")
    if dd["family_nav_on_asof"] and dd["family_nav_on_asof"] > 0:
        score += 20
        act.append("同族 %d/%d 只在 as_of 有净值：用同族成立公告/招募说明书推定本份额生效日" % (dd["family_nav_on_asof"], dd["family_size"]))
    if dd["estab_date"]:
        score += 10
        act.append("核验 fund.estab_date=%s 的官方出处（CSRC EID 成立公告 PDF 的成立日）" % dd["estab_date"])
    else:
        score += 15
        act.append("estab_date 为 NULL：先补档案（基金全称/成立公告），再判是否已过宽限")
    if dd["due_after"]:
        try:
            days = (d(dd["due_after"]) - d(ASOF)).days
            score += max(0, 30 - max(0, days) // 10)
        except Exception:
            pass
    cand.append({"fcode": c, "score": score, "name": dd["name"], "set": ("24" if c in S24 else "251"),
                 "verifiable": dd["verifiable"], "estab_date": dd["estab_date"],
                 "due_after": dd["due_after"], "family_nav_on_asof": dd["family_nav_on_asof"],
                 "actions": act,
                 "evidence_needed": ["CSRC EID 成立公告 PDF（sha256）", "招募说明书/份额发售公告", "同族份额净值序列"]})
cand.sort(key=lambda x: (-x["score"], x["fcode"]))
out["priority"] = cand[:40]
out["priority_total"] = len(cand)

print(json.dumps(out, ensure_ascii=False, default=str))