# -*- coding: utf-8 -*-
"""F-103 报告生成器（本地，只读 JSON 输入，不连库）。

输入：f103_raw.json（主探针）、f103_evidence_275.json（raw 实物+页面字段）
输出：f103_obligation.json / f103_obligation.md
"""
import json, math, os, sys
from datetime import date
from collections import Counter, OrderedDict

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(BASE, "..", "..", "..")))
raw = json.load(open(os.path.join(BASE, "f103_raw.json"), encoding="utf-8"))
ev = json.load(open(os.path.join(BASE, "f103_evidence_275.json"), encoding="utf-8"))

F251 = {r["fcode"]: r for r in raw["funds_251"]}
F24 = {r["fcode"]: r for r in raw["future_24"]}
SETS = raw["sets"]
BD = raw["meta"]["business_date"]
DUE_MIN = 0.97

def jb(code):
    return (ev.get(code) or {}).get("jbgk") or {}

def wd(s):
    return date.fromisoformat(s).strftime("%a") if s else None

def trading(s):
    """仓库 cn_calendar 判定；2027 无表时回退工作日口径，必须标注。"""
    if not s:
        return None, "no_date"
    d = date.fromisoformat(s)
    from fundana import cn_calendar
    ok = cn_calendar.is_trading_day(d)
    note = "ok" if d.year in cn_calendar.HOLIDAYS else "calendar_fallback_weekday_only"
    return ok, note

# ── 合并证据 ────────────────────────────────────────────────
def merge(r):
    c = r["fcode"]
    j = jb(c)
    o = dict(r)
    o["jbgk_estab"] = j.get("成立日期")
    o["jbgk_manager"] = (j.get("基金经理") or "").replace("&nbsp;", "").strip() or None
    o["jbgk_scale"] = j.get("净资产规模")
    o["jbgk_sha256"] = j.get("html_sha256")
    e = ev.get(c) or {}
    o["raw_objects"] = e.get("n_objects")
    o["jbgk_on_disk"] = bool(e.get("jbgk_on_disk"))
    o["announcement_hash_present"] = bool(e.get("any_announcement_url"))
    td, note = trading(r.get("estab_date"))
    o["estab_is_trading_day"] = td
    o["estab_calendar_note"] = note
    o["estab_weekday"] = wd(r.get("estab_date"))
    return o

M251 = [merge(F251[c]) for c in sorted(F251)]
M24 = [merge(F24[c]) for c in sorted(F24)]

# ── 压力测试 ────────────────────────────────────────────────
base_den, base_num = SETS["due_size"], raw["scenarios_meta"]["base_due"]["num"]
full_num = raw["scenarios_meta"]["base_full"]["num"]

def scen(label, den, num, note):
    need = math.ceil(round(den * DUE_MIN, 6))
    return OrderedDict(label=label, den=den, num=num, pct=round(100.0 * num / den, 4),
                       need=need, shortfall=need - num, passed=(num * 100 >= 97 * den), note=note)

verified251 = [c for c in F251 if F251[c]["verifiable"] == "verified"]
SCEN = [
    scen("(a) 251 只全部转入到期义务", base_den + 251, base_num,
         "分子不变：这些基金当天 0 净值，转入只增加分母"),
    scen("(b) 251 只中未验证者转入到期义务", base_den + (251 - len(verified251)), base_num,
         "已验证者留在宽限；实测 verified=%d，故与 (a) 同值" % len(verified251)),
    scen("(c) 24 只未来成立记录回补进 full 分母", SETS["pool_size"], full_num,
         "full 线（97% 在此仅作同一把尺子对照；full 自身门禁是 88%）"),
]
FROZEN_FULL = scen("(c') 冻结发布口径 full（8718 分母）", 8718, full_num, "publication 414f6da3 记录的 95.7559%")

# ── 可核实性 ────────────────────────────────────────────────
def dist(rows):
    c = Counter(r["verifiable"] for r in rows)
    return OrderedDict(verified=c.get("verified", 0),
                       vendor_declared=c.get("vendor_declared", 0),
                       unverifiable=c.get("unverifiable", 0),
                       total=len(rows))

VER = OrderedDict(
    set_251=dist(M251), set_24=dist(M24), union_275=dist(M251 + M24),
    reasons_251=dict(Counter(r["verifiable_reason"] for r in M251)),
    reasons_24=dict(Counter(r["verifiable_reason"] for r in M24)),
    estab_source_values=dict(Counter(str(r["estab_date"]) for r in M251)),
    family_nav_available=sum(1 for r in M251 if (r["family_nav_on_asof"] or 0) > 0),
)

# ── 优先清单 ────────────────────────────────────────────────
def prio(r):
    c = r["fcode"]
    if c in F24:
        return 100, ["A1", "A4", "A5"], [
            "按基金代码在 CSRC EID 公告库检索《基金合同生效公告》/《份额发售公告》，确认 %s 是否为真实成立日" % r["estab_date"],
            "若检索不到公告（当前 raw 里 0 条公告对象），把该日期登记为 vendor_placeholder，保持 unknown_lifecycle 保守计入",
            "核对同族份额（%d/%d 只在 %s 有净值）的成立日，判断本份额是否只是未开售" % (
                r["family_nav_on_asof"] or 0, r["family_size"] or 0, BD),
        ], ["CSRC EID 成立公告 PDF（sha256 落 raw_object）", "基金合同生效公告", "同族份额净值序列"]
    if r["pool_reason"] == "grace_new_fund":
        acts = [
            "同族 %d/%d 只在 %s 有净值 → 该基金已在运作，核验本份额的《增设份额公告》/份额生效日" % (
                r["family_nav_on_asof"] or 0, r["family_size"] or 0, BD),
            "核验 fund.estab_date=%s 的官方出处；若无法证实，按 vendor_declared 记录，不用它计算宽限" % r["estab_date"],
        ]
        return (90 if (r["due_after"] or "9999") <= "2027-02-01" else 70), ["A2", "A1", "A5"], acts, \
            ["CSRC EID 份额增设/成立公告", "招募说明书（份额类别生效日）", "同族净值序列"]
    return 60, ["A3", "A4"], [
        "fund.estab_date 与 jbgk 成立日期均为空：先用基金全称在 EID 检索成立公告补齐档案",
        "补齐前保持 unknown_lifecycle（不进 grace），到期日按 first_seen+31=%s 计" % (r["due_after"] or "null"),
    ], ["CSRC EID 成立公告 PDF", "基金全称/管理人档案", "招募说明书"]

PRIO = []
for r in M24 + M251:
    s, codes, acts, need = prio(r)
    PRIO.append(OrderedDict(fcode=r["fcode"], name=r["name"], set=("24" if r["fcode"] in F24 else "251"),
                            score=s, estab_date=r["estab_date"], due_after=r["due_after"],
                            verifiable=r["verifiable"], verifiable_reason=r["verifiable_reason"],
                            family=f"%d/%d" % (r["family_nav_on_asof"] or 0, r["family_size"] or 0),
                            actions=acts, action_codes=codes, evidence_needed=need))
PRIO.sort(key=lambda x: (-x["score"], x["due_after"] or "9999", x["fcode"]))
PRIO = PRIO[:40]

# ── JSON 交付 ───────────────────────────────────────────────
def slim(r):
    keep = ["fcode", "name", "type_text", "fund_status", "estab_date", "estab_source",
            "estab_verified_at", "jbgk_estab", "jbgk_manager", "jbgk_scale", "jbgk_sha256",
            "first_seen_date", "nav_rows", "obs_window", "last_nav_date", "pool", "pool_reason",
            "schedule_class", "schedule_reason", "due", "due_basis", "in_pool",
            "coverage_missing_type", "availability_state", "lifecycle_state", "due_after", "due_rule",
            "family_id", "family_size", "family_nav_on_asof", "verifiable", "verifiable_reason",
            "estab_is_trading_day", "estab_calendar_note", "estab_weekday",
            "raw_objects", "jbgk_on_disk", "announcement_hash_present"]
    return OrderedDict((k, r.get(k)) for k in keep)

doc = OrderedDict()
doc["meta"] = OrderedDict(
    defect="F-103 真实披露义务核验", stage="Stage 6.17", generated_at="2026-12-13",
    business_date=BD, as_of=BD, db_uri="file:/app/var/db/fundana.db?mode=ro (uri=True)",
    image="fundana:1.0.28", sqlite="3.46.1", readonly=True,
    three_state="生产生效口径的只读复算（非代码实现声明、非隔离验证）",
    probes=["f103_probe0_schema.py", "f103_probe1_pool.py", "f103_probe2_tables.py",
            "f103_probe3_raw.py", "f103_probe4_share.py", "f103_probe5_facts.py",
            "f103_probe6_main.py", "f103_probe10_evidence.py", "f103_probe11_all.py"],
    frozen_publication=OrderedDict(
        publication_id="414f6da355584fa7be935d61eb20e5ff", generation=102,
        coverage_pct=95.7559, coverage_basis="active_pilot",
        context_id="0b52fa3767a4f30ace88b1caea24aaae", context_included=8718,
        note="publication 记录的分母是 8718；1.0.28 现行代码把 24 只未来成立日由 monitor 改判 unknown，"
             "分母变为 8742（8718+24），分子同为 8348。"),
)
doc["sources"] = OrderedDict(
    tables=OrderedDict(
        fund="fcode,name,type_text,type_group,estab_date,estab_source,estab_verified_at,fund_status,first_seen_date,last_seen_date (9219 行)",
        fund_nav_daily="fcode,nav_date,unit_nav,acc_nav,growth_pct,nav_source,raw_sha256,revision_no,date_evidence (10,468,775 行)",
        fund_lifecycle="fcode,status,effective_date,last_nav_date,reason,source,raw_json (1863 行)",
        fund_lifecycle_state="fcode,lifecycle_state,disclosure_state,availability_state,estab_date,first_nav_date,last_nav_date,evidence (9215 行)",
        src_jbgk_profile="code,business_date,observed_at,estab_date,asset_scale,raw_sha256 (11568 行)",
        raw_object="sha256,url,http_status,fetched_at,bytes_gz,content_type (95,873 行；磁盘 4,810 个 .gz)",
        universe_scope_v2="context_id,fcode,included,reason,pool,estab_date,first_nav_date,last_nav_date,nav_on_date (156,661 行)",
        publication="publication_id,generation,nav_as_of,coverage_pct,coverage_basis (101 行)",
        fund_share_class="fcode,family_id,class_letter,is_primary (9219 行)",
    ),
    sql=raw["sql"],
    code_paths=OrderedDict(
        classify="fundana/universe.py:136-188",
        estab_verified="fundana/universe.py:123-133",
        cadence="fundana/navcadence.py:101-202",
        due_basis="fundana/coverage_policy.py:253-310",
        build_row="fundana/coverage_policy.py:332-437",
        summarize="fundana/coverage_policy.py:468-648",
        grace_due="fundana/coverage_policy.py:564-573",
    ),
)
doc["sets"] = OrderedDict(
    pool_size=SETS["pool_size"], due_size=SETS["due_size"],
    noseries_in_pool=SETS["noseries_in_pool"], noseries_251=SETS["noseries_251"],
    future_24=SETS["future_estab_unverified"],
    intersection=SETS["intersection_size"], union=SETS["union_size"],
    noseries_already_due=SETS["noseries_already_due"],
    breakdown=raw["noseries_breakdown"],
    members_251=[r["fcode"] for r in M251], members_24=[r["fcode"] for r in M24],
)
doc["scenarios"] = SCEN + [FROZEN_FULL]
doc["scenarios_meta"] = raw["scenarios_meta"]
doc["verifiability"] = VER
doc["funds_251"] = [slim(r) for r in M251]
doc["future_24"] = [slim(r) for r in M24]
doc["priority"] = PRIO
doc["priority_total"] = len(M24) + len(M251)
json.dump(doc, open(os.path.join(BASE, "f103_obligation.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("json ok", os.path.getsize(os.path.join(BASE, "f103_obligation.json")))
print(json.dumps(SCEN, ensure_ascii=False, indent=1))
print(json.dumps(VER, ensure_ascii=False))
print("prio", len(PRIO), PRIO[0]["fcode"], PRIO[-1]["fcode"])
