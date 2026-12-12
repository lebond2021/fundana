# -*- coding: utf-8 -*-
"""F-94 stage616: build corporate_action_gap.json from collected read-only evidence."""
import json, os, hashlib, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(BASE, "..", "..", ".."))
def P(*a): return os.path.join(BASE, *a)
def R(*a): return os.path.join(REPO, *a)
def load(p):
    with open(p, encoding="utf-8") as f: return json.load(f)

inp   = load(P("f94_final_inputs.json"))
ann   = load(P("f94_ann.json"))
sha_v = load(P("f94_shaverify.json"))
rawf  = load(P("f94_rawfiles.json"))
que   = load(P("f94_queue.json"))
v2    = load(R("audit", "2026-12-api-audit", "stage613", "dividend_evidence_v2.json"))
s615  = load(R("audit", "2026-12-api-audit", "stage615", "action_gap_record.json"))

nav   = {(r["fcode"], r["nav_date"]): r for r in inp["nav"]}
sc    = {r["fcode"]: r for r in inp["share_class"]}
fam   = {}
for r in inp["family"]: fam.setdefault(r["family_id"], []).append(r["fcode"])
metric= {r["fcode"]: r for r in inp["metric"]}
robj  = {r["sha256"]: r for r in inp["raw_object"]}
verified = {r["sha256"]: r for r in sha_v["rows"]}
hostf = {}
for r in (rawf.get("rows") or []):
    hostf[r.get("sha256")] = r.get("exists")
gaps  = sorted(inp["gap"], key=lambda g: g["date"], reverse=True)

MANUAL = {
  "015771": {
    "value_per_10": 0.200, "value_per_share": 0.02,
    "parse_method": "manual_label_order_pypdf",
    "quote": "收益分配基准日 2026年11月4日 / 基准日基金份额净值 1.0617 / 基准日基金可供分配利润 66,463,564.02 / 应分配金额 - / 本次分红方案 0.200",
    "note": "公告为竖排两栏版式，自动解析器返回 unmapped（amounts_seen 为空）；金额由人工按标签顺序从 PDF 文本块读出：0.200 元/10 份 = 0.02 元/份。",
  }
}

# --- 公告唯一性 ---
ann_ids = {}
for fc, c in ann["cases"].items():
    for p in (c.get("parsed") or []):
        if p.get("pdf_sha256"): ann_ids.setdefault(p["pdf_sha256"], []).append(fc)
shared_pdf = {k: v for k, v in ann_ids.items() if len(v) > 1}

rows = []
for g in gaps:
    fc, d, pd = g["fcode"], g["date"], g["prev_date"]
    cur, prev = nav[(fc, d)], nav[(fc, pd)]
    du = round(cur["unit_nav"] - prev["unit_nav"], 6)
    da = round(cur["acc_nav"] - prev["acc_nav"], 6)
    implied = round(da - du, 6)
    unit_ret = round((cur["unit_nav"] / prev["unit_nav"] - 1) * 100, 4)
    acc_ret  = round((cur["acc_nav"] / prev["acc_nav"] - 1) * 100, 4)
    scrow = sc.get(fc, {})
    fam_id = scrow.get("family_id")
    sibs = [{"fcode": x, "class_letter": next((y["class_letter"] for y in inp["family"] if y["fcode"] == x), None),
             "in_queue": x in {z["fcode"] for z in gaps}} for x in fam.get(fam_id, []) if x != fc]

    case = ann["cases"].get(fc, {})
    parsed = (case.get("parsed") or [{}])[0]
    per_share = None; basis = None; parse_method = parsed.get("parse_method")
    if parsed.get("value_per_10") is not None:
        per_share = round(parsed["value_per_10"] / 10.0, 6); basis = "CNY_per_10_shares"
    elif fc in MANUAL:
        per_share = MANUAL[fc]["value_per_share"]; basis = "CNY_per_10_shares"
        parse_method = MANUAL[fc]["parse_method"]
    residual = round(per_share - implied, 9) if per_share is not None else None

    cur_sha = cur.get("raw_sha256"); prev_sha = prev.get("raw_sha256")
    o = robj.get(cur_sha, {})
    flags = []
    if parsed.get("ex_date") and parsed.get("ex_date") != d: flags.append("ex_date_offset_%s_vs_%s" % (parsed["ex_date"], d))
    if fc in MANUAL: flags.append("announcement_parse_manual")
    if cur_sha in shared_pdf: flags.append("announcement_shared_by_queue_codes")
    if cur.get("growth_pct") is None: flags.append("vendor_growth_null")
    if cur.get("nav_source") == "em_pzd": flags.append("nav_source_em_pzd_but_queue_label_em_b1")
    if any(s["in_queue"] for s in sibs): flags.append("same_fund_multi_share_in_queue")
    if cur_sha is None: flags.append("queue_raw_sha256_null")
    if verified.get(cur_sha, {}).get("sha256_raw_matches") is not True: flags.append("sha_unverified")
    if g["source"] != (cur.get("nav_source") or ""): flags.append("queue_source_label_mismatch")
    gdiff = round(cur["growth_pct"] - acc_ret, 4) if cur.get("growth_pct") is not None else None
    if gdiff is not None and abs(gdiff) > 0.006: flags.append("vendor_growth_inconsistent_with_acc")

    rows.append({
        "gap_id": g["gap_id"], "fund_code": fc,
        "fund_name": next((x["fund"][0]["name"] for x in que.get("detail") or []
                           if x["gap"]["fcode"] == fc and x.get("fund")), None),
        "fund_meta": next(({k: x["fund"][0].get(k) for k in ("type_text", "type_group", "company_name", "fund_status", "estab_date")}
                           for x in que.get("detail") or [] if x["gap"]["fcode"] == fc and x.get("fund")), None),
        "share": {"family_id": fam_id, "class_letter": scrow.get("class_letter"),
                  "is_primary": scrow.get("is_primary"), "siblings": sibs,
                  "same_fund_multi_share_in_queue": any(s["in_queue"] for s in sibs)},
        "prev_nav_date": pd, "nav_date": d,
        "prev_nav": {"unit": prev["unit_nav"], "acc": prev["acc_nav"], "nav_source": prev.get("nav_source")},
        "nav": {"unit": cur["unit_nav"], "acc": cur["acc_nav"], "nav_source": cur.get("nav_source")},
        "vendor_growth_pct": cur.get("growth_pct"),
        "vendor_growth_basis": "acc_nav_derived_2dp" if cur.get("growth_pct") is not None else None,
        "unit_return_pct": unit_ret, "acc_return_pct": acc_ret,
        "vendor_growth_vs_acc_return_pp": gdiff,
        "delta_unit": du, "delta_acc": da,
        "implied_amount_per_share": implied,
        "queue": {"signal": g["signal"], "status": g["status"], "amount_unknown_flag": g["amount_unknown"],
                  "priority": g["priority"], "attempts": g["attempts"], "revision": g["revision"],
                  "source": g["source"], "raw_sha256": g["raw_sha256"],
                  "candidate_ex_date": g["candidate_ex_date"],
                  "candidate_ex_date_is_true_ex_date": (parsed.get("ex_date") == d) if parsed.get("ex_date") else None,
                  "observed_at": g["observed_at"], "available_at": g["available_at"],
                  "created_at": g["created_at"], "updated_at": g["updated_at"],
                  "event_id": g["event_id"], "note": g["note"]},
        "delta_check": {"nav_change_db": g["nav_change"], "nav_change_recomputed": du,
                        "acc_change_db": g["acc_change"], "acc_change_recomputed": da,
                        "implied_db": g["implied_amount"], "implied_recomputed": implied,
                        "consistent": (round(g["nav_change"] - du, 6) == 0 and round(g["acc_change"] - da, 6) == 0
                                       and round((g["implied_amount"] or 0) - implied, 6) == 0)},
        "registered_event": None,
        "registered_event_note": "fund_corporate_action 中无该 fcode 的任何事件行；fund_corporate_action_state 亦无该 fcode 行。无事件 ≠ 无分红。",
        "raw_evidence": {
            "nav_row_sha256": {"prev": prev_sha, "current": cur_sha},
            "queue_row_raw_sha256": g["raw_sha256"],
            "raw_object": {"url": o.get("url"), "fetched_at": o.get("fetched_at"), "raw_size": o.get("raw_size"),
                           "http_status": o.get("http_status"), "content_type": o.get("content_type"), "origin": o.get("origin")} if o else None,
            "sha256_raw_verified": verified.get(cur_sha, {}).get("sha256_raw_matches"),
            "host_raw_file": hostf.get(cur_sha),
            "storage": "raw_object(生产库 gz blob)；宿主 var/raw/sha256 未保留该 sha",
        },
        "announcement": {
            "ann_id": parsed.get("ann_id") or (case.get("div_candidates") or [{}])[0].get("ann_id"),
            "title": (case.get("div_candidates") or [{}])[0].get("title"),
            "publish_date": (case.get("div_candidates") or [{}])[0].get("publish"),
            "pdf_path": (parsed.get("pdf_path") or "").replace("\\", "/"),
            "pdf_sha256": parsed.get("pdf_sha256"),
            "pdf_bytes": parsed.get("pdf_bytes"),
            "value_per_10": parsed.get("value_per_10") if fc not in MANUAL else MANUAL[fc]["value_per_10"],
            "value_per_share": per_share, "amount_basis": basis,
            "share_basis_raw": parsed.get("share_basis_raw"),
            "amounts_seen": parsed.get("amounts_seen"), "codes_seen": parsed.get("codes_seen"),
            "class_groups": parsed.get("class_groups"),
            "record_date": parsed.get("record_date"), "ex_date": parsed.get("ex_date"), "pay_date": parsed.get("pay_date"),
            "parse_method": parse_method,
            "raw_text": parsed.get("raw_text"),
            "manual_quote": MANUAL[fc]["quote"] if fc in MANUAL else None,
            "manual_note": MANUAL[fc]["note"] if fc in MANUAL else None,
            "residual_per_share": residual,
            "match_exact": (residual is not None and abs(residual) < 1e-9),
            "shared_with_queue_codes": [c for c in shared_pdf.get(parsed.get("pdf_sha256"), []) if c != fc],
        },
        "amount_known": per_share is not None,
        "amount_known_basis": ("公告原文逐份金额 %.6f 元/份，与净值推导值 %.6f 元/份残差 %s" % (per_share, implied, residual)) if per_share is not None else "无公告原文，金额不可证实",
        "economic_semantics": "real_dividend" if per_share is not None else "unverifiable",
        "evidence_strength": "high" if (per_share is not None and abs(residual or 0) < 1e-9) else ("medium" if per_share is not None else "low"),
        "date_alignment": ("exact" if parsed.get("ex_date") == d else ("offset" if parsed.get("ex_date") else "unknown")),
        "flags": flags,
        "metric_context": {"return_basis": metric.get(fc, {}).get("return_basis"),
                           "total_return_pct_365d": metric.get(fc, {}).get("total_return_pct"),
                           "end_date": metric.get(fc, {}).get("end_date")},
    })

# ---------- announcement_reuse ----------
v2_codes = sorted({r["fcode"] for r in v2["records"]})
q_codes = {r["fund_code"] for r in rows}
inter = sorted(set(v2_codes) & q_codes)
per_cand = {}
for r in rows:
    fc = r["fund_code"]
    per_cand[fc] = {
        "prior_artifact": None, "prior_record": False,
        "prior_note": "stage613 dividend_evidence_v2 的 15 只基金不含本代码（按 fcode 与名称双查均为 0）",
        "new_evidence": {"ann_id": r["announcement"]["ann_id"], "pdf_path": r["announcement"]["pdf_path"],
                         "pdf_sha256": r["announcement"]["pdf_sha256"],
                         "value_per_10": r["announcement"]["value_per_10"],
                         "value_per_share": r["announcement"]["value_per_share"],
                         "ex_date": r["announcement"]["ex_date"], "record_date": r["announcement"]["record_date"],
                         "pay_date": r["announcement"]["pay_date"],
                         "codes_seen": r["announcement"]["codes_seen"],
                         "class_groups": r["announcement"]["class_groups"],
                         "share_basis_raw": r["announcement"].get("share_basis_raw"),
                         "split_factor": None,
                         "split_note": "窗口内无拆分/折算公告（split_candidates 为空），本条为现金分红",
                         "version": {"ann_id": r["announcement"]["ann_id"],
                                     "publish_date": r["announcement"]["publish_date"],
                                     "pdf_sha256": r["announcement"]["pdf_sha256"],
                                     "pdf_bytes": r["announcement"]["pdf_bytes"]},
                         "residual": r["announcement"]["residual_per_share"],
                         "parse_method": r["announcement"]["parse_method"]},
        "reused_pdf": False,
    }

reuse = {
    "prior_artifacts": [
        {"path": "audit/2026-12-api-audit/stage613/dividend_evidence_v2.json", "schema": v2.get("schema"),
         "generated_at": v2.get("generated_at"), "records": len(v2["records"]),
         "counts": v2.get("counts"), "covers_codes": v2_codes, "reused_for_queue": False,
         "reason": "覆盖基金集合与队列 15 只无交集（交集 0 只 / 0 条）"},
        {"path": "audit/2026-12-api-audit/stage613/corp_action_consistency.json",
         "records": 20, "kind": "内部一致性（Δacc-Δnav≈每份分红），非公告级证明",
         "reused_for_queue": False, "reason": "同上，无交集"},
        {"path": "audit/2026-12-api-audit/stage612/dividend_evidence.json", "kind": "list 形态早期版本",
         "reused_for_queue": False, "reason": "被 stage613 v2 取代；同样不含队列代码"},
        {"path": "audit/2026-12-api-audit/stage615/action_gap_record.json",
         "kind": "生产 CLI 原始输出（detected 15 / inserted 15 / repeated 0 / skipped_final 0 / amount_unknown 0）",
         "reused_for_queue": True, "reason": "队列来源与运行统计的唯一原始记录（run 表无对应 run）"},
    ],
    "intersection": {"stage613_v2_funds": len(v2_codes), "queue_funds": len(q_codes),
                     "intersection_funds": len(inter), "intersection_codes": inter,
                     "shared_ann_ids": 0,
                     "name_level_intersection": 0,
                     "conclusion": "既有 25 条公告调查 / 20 条正式公告金额证据与本次 15 条候选零交集，无法复用任何既有原文；必须为 15 只新取公告（本轮实取 13 个唯一 PDF）。"},
    "new_evidence": {"unique_announcements": len({r["announcement"]["pdf_sha256"] for r in rows}),
                     "pdf_dir": "audit/2026-12-api-audit/stage613/pdf_cache",
                     "pdf_stat_code_level": ann.get("pdf_stat"),
                     "pdf_new_unique": len({r["announcement"]["pdf_sha256"] for r in rows}),
                     "pdf_reused_from_prior_round": 0,
                     "pdf_mtime": "2026-12-12T22:55",
                     "pdf_cache_total": 54,
                     "split_or_conversion_announcements": 0,
                     "reliable_original_coverage_rows": sum(1 for r in rows if r["announcement"]["pdf_sha256"]),
                     "note": "13 个唯一 PDF 全部为本轮新下载（mtime 2026-12-12T22:55）；pdf_stat 的 pdf_cached=2 是同一公告被两个份额代码先后取用（000402/021220、007616/021430），非跨轮复用。"},
    "per_candidate": per_cand,
}

# ---------- state_machine ----------
cag_cols = que.get("cag_cols") or [c["name"] for c in []]
DDL_COMMENT = {
 "gap_id": "sha1(fcode|date|signal)[:20]", "date": "观测到的业务日", "prev_date": "上一个有净值的业务日",
 "candidate_ex_date": "推定除息/拆分日（通常等于 date）",
 "signal": "acc_divergence / split_jump / unit_only_drop / weekly_gap", "raw_value": "原始值（不换算）",
 "raw_unit": "per_share / per_10_shares / factor / pct", "nav_change": "当日单位净值变化",
 "acc_change": "当日累计净值变化", "implied_amount": "推导金额（per_share，仅参考）",
 "amount_unknown": "1=金额未证实；0=detect 时对 acc_divergence 硬编码",
 "source": "证据来源（em_pzd / em_b1 / ...）", "priority": "1 正式榜/年化翻转/accum_proxy，2 周频，3 其它",
 "status": "detected / confirmed_event / amount_unknown / conflict / not_event / insufficient_evidence / resolved",
 "event_id": "确认后关联 fund_corporate_action.event_id",
}
COLTYPE = {
 "gap_id":"TEXT PK","fcode":"TEXT NOT NULL","date":"TEXT NOT NULL","prev_date":"TEXT","candidate_ex_date":"TEXT",
 "signal":"TEXT NOT NULL","raw_value":"REAL","raw_unit":"TEXT","nav_change":"REAL","acc_change":"REAL",
 "implied_amount":"REAL","amount_unknown":"INTEGER NOT NULL DEFAULT 1","source":"TEXT NOT NULL","raw_sha256":"TEXT",
 "observed_at":"TEXT NOT NULL","available_at":"TEXT","priority":"INTEGER NOT NULL DEFAULT 3",
 "attempts":"INTEGER NOT NULL DEFAULT 0","status":"TEXT NOT NULL DEFAULT 'detected'","event_id":"TEXT",
 "note":"TEXT","revision":"INTEGER NOT NULL DEFAULT 1","created_at":"TEXT NOT NULL","updated_at":"TEXT NOT NULL",
}
state_machine = {
 "table": "corporate_action_gap",
 "migration": {"file": "fundana/migrations/0066_corporate_action_gap.sql", "lines": 50,
               "sha256": "b801d9afd53ad148055505272d6784307224c50ac3a747279f4da58f80eccba8",
               "applied_at": "2026-12-12T12:54:59+08:00", "version_row": "0066_corporate_action_gap.sql"},
 "columns": [{"name": c, "type": COLTYPE.get(c), "comment": DDL_COMMENT.get(c)} for c in cag_cols],
 "unique": ["(fcode, date, signal)"],
 "indexes": ["idx_cag_status(status, priority, date)", "idx_cag_fcode(fcode, date)"],
 "revision_table": {"name": "corporate_action_gap_revision",
                    "columns": ["gap_id","revision","status","amount_unknown","event_id","note","actor","created_at"],
                    "pk": "(gap_id, revision)", "append_only": True},
 "status_enum_code": ["detected","confirmed_event","amount_unknown","conflict","not_event","insufficient_evidence","resolved"],
 "status_enum_db": None,
 "status_check_constraint": False,
 "final_states": ["confirmed_event","not_event","resolved"],
 "non_final_states": ["detected","amount_unknown","conflict","insufficient_evidence"],
 "signal_enum_code": ["acc_divergence","split_jump","unit_only_drop","weekly_gap"],
 "signal_with_writer": ["acc_divergence","split_jump","unit_only_drop"],
 "signal_without_writer": ["weekly_gap"],
 "transitions": [
   {"from":"(none)","to":"detected","writer":"actiongap.record() 首次 INSERT","amount_unknown":"取 detect 值（acc_divergence=0 / split_jump,unit_only_drop=1）"},
   {"from":"detected","to":"detected","writer":"actiongap.record() 重复命中（attempts+1，stats.repeated）","amount_unknown":"不变"},
   {"from":"非终态","to":"confirmed_event","writer":"actiongap.resolve(status=confirmed_event, event_id=...)","amount_unknown":"event_id 非空 → 0"},
   {"from":"非终态","to":"amount_unknown","writer":"actiongap.resolve(status=amount_unknown)（人工 CLI）","amount_unknown":"无 event_id → 保持原值（通常仍为 0，语义自相矛盾）"},
   {"from":"非终态","to":"conflict / not_event / insufficient_evidence","writer":"actiongap.resolve() 人工","amount_unknown":"无 event_id → 保持原值"},
   {"from":"终态","to":"终态","writer":"record() 跳过（attempts+1，stats.skipped_final）","amount_unknown":"不变"},
 ],
 "amount_unknown_semantics": {
   "intended": "1 = 金额未由公告证实（仅推导线索）；0 = 金额已证实",
   "actual": "detect() 对 acc_divergence 分支直接写 0（fundana/actiongap.py:128-131），与是否存在公告无关；split_jump / unit_only_drop 分支写 1（:125-127, :136-142）",
   "db_default": 1,
   "written_by_detect": {"acc_divergence": 0, "split_jump": 1, "unit_only_drop": 1},
   "written_by_resolve": "amount_unknown = 0 if event_id else row[1]（fundana/actiongap.py:202-215）",
 },
 "amount_unknown_state_reachable": False,
 "reachability_analysis": [
   "代码中没有任何路径把 status 写成 'amount_unknown'：detect() 只产出 'detected'，record() 的 UPDATE 不改 status，resolve() 是唯一改 status 的入口且只能由 CLI 手工调用（cli.py action-gap --resolve --status amount_unknown）。",
   "因此该状态在自动链路里不可达；本次 15 条全部停在 'detected'，与是否已知金额无关。",
   "即便人工置为 'amount_unknown'，它也不在 FINAL 中 → 每次 detect 都会 repeated 命中（attempts 递增但状态不变），形成永不收敛的工作项。",
 ],
 "why_amount_unknown_count_zero": [
   "1) 统计口径：summary() 统计的是 amount_unknown=1 的**行数**（SELECT COUNT(*) WHERE amount_unknown=1），不是 status='amount_unknown' 的条数。",
   "2) 15 条全部 signal=acc_divergence，detect() 在该分支硬编码 amount_unknown=0（actiongap.py:128-131），所以计数必然为 0。",
   "3) 该标志与公告是否已核实完全无关：本轮 15 条虽全部有公告原文，但即使一条公告都没有，计数同样是 0。",
   "4) split_jump / unit_only_drop 分支会写 1，本次队列中没有这两种 signal，故没有机会出现 1。",
   "结论：amount_unknown=0 不能作为「金额已知」的证据；反之 amount_unknown=1 也只能说明走了推导分支。",
 ],
 "defects": [
   {"id":"D1","severity":"high","desc":"amount_unknown 标志与语义脱钩：acc_divergence 恒 0、split_jump/unit_only_drop 恒 1，没有任何字段区分「推导金额」与「公告证实金额」。"},
   {"id":"D2","severity":"high","desc":"status='amount_unknown' 无自动写入路径，且不在 FINAL 中；一旦人工置入将无限 repeated。"},
   {"id":"D3","severity":"medium","desc":"priority 恒为 3：cli.py:1370 调 detect 未传 priority_of，15 只全部在最新 screen_pick 正式榜内却仍是 priority=3，与迁移注释的语义（1=正式榜）不符。"},
   {"id":"D4","severity":"high","desc":"raw_sha256 恒 NULL：detect 不设置该字段，record 直接取 g.get('raw_sha256')，队列行无法自证原始证据；本次只能借 fund_nav_daily.raw_sha256 反查。"},
   {"id":"D5","severity":"medium","desc":"source 标签失真：record 默认 source='em_b1'，而实际有 4 条来自 em_pzd 序列（005019/016210/020569/020083 的当日行 nav_source=em_pzd）。"},
   {"id":"D6","severity":"medium","desc":"status 无 CHECK 约束，非法状态可直接写入；仅 resolve() 在 Python 层校验。"},
   {"id":"D7","severity":"medium","desc":"candidate_ex_date 直接取观测日 date，不是真实除息日；007616/021430 实测公告除息日 2026-11-17 而队列 date=2026-11-18。"},
   {"id":"D8","severity":"high","desc":"闭环依赖事件表，而事件表只覆盖 175/9219 只（1.9%）；15 只全部在覆盖之外，_registered() 永远返回 False，队列无法自动收敛。"},
   {"id":"D9","severity":"low","desc":"队列由手工 CLI 触发，run/run_stage 无对应记录（2026-12-12 13:16:35 无 run），provenance 只存在于 stage615/action_gap_record.json。"},
   {"id":"D10","severity":"low","desc":"weekly_gap signal 在 SIGNALS 中声明但无任何写入路径。"},
 ],
}

# ---------- summary ----------
by_sig = {}; by_stat = {}
for r in rows:
    by_sig[r["queue"]["signal"]] = by_sig.get(r["queue"]["signal"], 0) + 1
    by_stat[r["queue"]["status"]] = by_stat.get(r["queue"]["status"], 0) + 1
summary = {
 "queue_total": len(rows),
 "distinct_funds": len({r["fund_code"] for r in rows}),
 "distinct_fund_families": len({r["share"]["family_id"] for r in rows}),
 "same_fund_multi_share_pairs": sorted({tuple(sorted({s["fcode"] for s in r["share"]["siblings"] if s["in_queue"]} | {r["fund_code"]}))
                                 for r in rows if r["share"]["same_fund_multi_share_in_queue"]}),
 "by_signal": by_sig, "by_status": by_stat,
 "queue_created_at": "2026-12-12T13:16:35+08:00",
 "queue_unchanged_since_creation": True,
 "db_amount_unknown_flag_zero_rows": sum(1 for r in rows if r["queue"]["amount_unknown_flag"] == 0),
 "amount_known_rows": sum(1 for r in rows if r["amount_known"]),
 "reliable_announcement_coverage_rows": sum(1 for r in rows if r["announcement"]["pdf_sha256"]),
 "reliable_announcement_coverage_unique_pdfs": len({r["announcement"]["pdf_sha256"] for r in rows}),
 "unknown_rows": sum(1 for r in rows if not r["amount_known"]),
 "economic_semantics": {"real_dividend": sum(1 for r in rows if r["economic_semantics"] == "real_dividend"),
                        "split_or_conversion": 0, "vendor_basis_mismatch": 0, "no_event": 0,
                        "unverifiable": sum(1 for r in rows if r["economic_semantics"] == "unverifiable")},
 "evidence_strength": {"high": sum(1 for r in rows if r["evidence_strength"] == "high"),
                       "medium": sum(1 for r in rows if r["evidence_strength"] == "medium"),
                       "low": sum(1 for r in rows if r["evidence_strength"] == "low")},
 "caveats": {"announcement_parse_manual": sum(1 for r in rows if "announcement_parse_manual" in r["flags"]),
             "ex_date_offset": sum(1 for r in rows if any(f.startswith("ex_date_offset") for f in r["flags"])),
             "vendor_growth_null": sum(1 for r in rows if r["vendor_growth_pct"] is None),
             "nav_source_em_pzd_but_queue_label_em_b1": sum(1 for r in rows if "nav_source_em_pzd_but_queue_label_em_b1" in r["flags"])},
 "registered_events_rows": 0,
 "prior_evidence_intersection": {"stage613_v2_funds": len(v2_codes), "intersection_funds": len(inter), "intersection_rows": 0},
 "event_table_coverage": {"funds_total": 9219, "fca_funds": 175, "fca_rows_snapshot": 15567,
                          "state_funds": 301, "pzd_profile_funds": 8752,
                          "pct_funds_with_events": 1.9, "pct_funds_with_state": 3.3},
 "implied_vs_announcement": {"exact_match_rows": sum(1 for r in rows if r["announcement"]["match_exact"]),
                             "max_abs_residual": max(abs(r["announcement"]["residual_per_share"] or 0) for r in rows)},
 "all_delta_checks_consistent": all(r["delta_check"]["consistent"] for r in rows),
 "growth_pct_matches_acc_return": sum(1 for r in rows if r["vendor_growth_pct"] is not None
     and abs(r["vendor_growth_pct"] - r["acc_return_pct"]) <= 0.006),
 "growth_pct_compared": sum(1 for r in rows if r["vendor_growth_pct"] is not None),
 "growth_pct_outliers": [{"fund_code": r["fund_code"], "vendor_growth_pct": r["vendor_growth_pct"],
                          "acc_return_pct": r["acc_return_pct"], "diff_pp": r["vendor_growth_vs_acc_return_pp"],
                          "note": "供应商 growth 与库内累计净值反推差 %.4f 个百分点；金额判定走 Δacc−Δunit，不受影响" % (r["vendor_growth_vs_acc_return_pp"] or 0)}
                         for r in rows if "vendor_growth_inconsistent_with_acc" in r["flags"]],
 "scheduled_run_link": {"queue_observed_at": "2026-12-12T13:16:35+08:00",
                        "nearest_runs": ["20261212T125636-daily-99fb95 (success)", "20261212T130150-fuse-8c5271",
                                          "20261212T130215-screen-5606b7", "20261212T225000-daily-00111d (running)"],
                        "run_attribution": "无对应 run，队列为手工 CLI 触发"},
}

limitations = [
 "队列 15 行的 corporate_action_gap.raw_sha256 全部为 NULL（代码缺陷 D4）；本报告的原始 sha 取自同一业务日的 fund_nav_daily.raw_sha256，并用容器内解压校验 sha256(原始字节)==raw_object.sha256（17/17 通过）。",
 "宿主 var/raw/sha256 下这批 sha 的文件均不存在（exists=false）；原文只存在于生产库 raw_object（gz blob），复现需要 docker exec fundana-api。",
 "007616 / 021430 的 2026-11-17 净值行在库内与供应商侧都不存在（快照 showday[1] 已是 11-18），队列 date=11-18 为观测日而非真实除息日；金额仍由公告证实（0.06 元/份，除息日 11-17）。",
 "015771 公告为竖排两栏版式，自动解析器返回 unmapped；0.200 元/10 份由人工按 PDF 标签顺序核对，属人工判读而非自动抽取。",
 "fund_corporate_action 仅覆盖 175/9219 只（1.9%），fund_corporate_action_state 覆盖 301 只（3.3%）；15 只全部在覆盖之外，因此「无已登记事件」不能推出「无分红」。",
 "22:50 daily run 在本轮采样时（2026-12-12T23:07）仍在 running，fund_corporate_action 行数仍在增长；本报告只对 13:16:35 入队且此后未变的 15 条负责。",
 "公告金额以场外披露 PDF 原文为准，未做交易所/登记结算级别的二次核验；除息日、权益登记日、发放日直接引用公告文本。",
 "未核对各基金合同/招募说明书中关于分配比例、是否含税、红利再投净值口径的细则，也未做全序列复权重算（本轮只做缺口核实）。",
 "供应商 growth_pct 为 2 位小数的累计净值口径，不能与单位净值跌幅直接比较；007616/021430 当日 growth_pct 为 NULL（em_b1_prev 补位行），由累计净值反推 acc_ret 0.0959%/0.1058%。",
 "amount_unknown=0 仅代表走了 acc_divergence 推导分支，不构成金额已知的证明；本报告的「金额已知」判定完全基于公告原文与残差 0。",
 "state_machine 的字段/状态结论来自代码与 DDL 静态阅读 + 生产表实况，未在隔离环境构造非法状态做写入测试（只读取证约束）。",
]

out = {
 "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
 "source": {
   "queue": "生产库 corporate_action_gap（docker exec fundana-api，sqlite3 mode=ro）",
   "nav": "fund_nav_daily / raw_object（生产库只读，sha 已校验）",
   "announcements": "eastmoney JJGG API + pdf.dfcfw.com PDF 原文（13 个唯一公告，本轮新取）",
   "prior_evidence": "audit/2026-12-api-audit/stage613/dividend_evidence_v2.json + stage615/action_gap_record.json",
   "code": "fundana/actiongap.py, fundana/corporate.py, fundana/collect.py:377-382, fundana/fetch/parsers.py:928-989, fundana/cli.py:1350-1385, fundana/migrations/0066_corporate_action_gap.sql",
   "schema": "0066", "publication_generation": 101,
   "publication_id": "fa61297bca14475db0201776d3327dfa", "nav_as_of": "2026-12-11",
   "snapshot_at": "2026-12-12T23:07:48+08:00",
 },
 "queue_rows": rows,
 "announcement_reuse": reuse,
 "state_machine": state_machine,
 "summary": summary,
 "limitations": limitations,
}

p = P("corporate_action_gap.json")
with open(p, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)
print("WROTE", p, os.path.getsize(p))
print("rows", len(rows), "known", summary["amount_known_rows"], "cov", summary["reliable_announcement_coverage_unique_pdfs"],
      "unknown", summary["unknown_rows"], "exact", summary["implied_vs_announcement"])
print("flags:", {k: sum(1 for r in rows if k in r["flags"]) for k in ["announcement_parse_manual","vendor_growth_null","nav_source_em_pzd_but_queue_label_em_b1","same_fund_multi_share_in_queue","queue_source_label_mismatch"]})
print("offset:", [r["fund_code"] for r in rows if any(f.startswith("ex_date_offset") for f in r["flags"])])
print("growth_check", summary["growth_pct_matches_acc_return"], "/", summary["growth_pct_compared"], "delta_ok", summary["all_delta_checks_consistent"])
print("name_missing:", [r["fund_code"] for r in rows if not r["fund_name"]])
print("pairs", summary["same_fund_multi_share_pairs"])
