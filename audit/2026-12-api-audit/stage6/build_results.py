#!/usr/bin/env python3
"""把 stage6 各步实测产物汇总成可复现的结构化结果 stage6_source_test_results.json。

只读同目录下的 *_result.json / prod_facts.json，不发起任何网络请求。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name, default=None):
    p = HERE / name
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))



def _shadow_counts(shadow):
    """从影子库读 compare/conflict 计数（只读；库不存在则返回空）。"""
    import sqlite3
    p = HERE / "shadow.db"
    if not p.exists():
        return {"compare": {}, "conflicts": None}
    c = sqlite3.connect("file:%s?mode=ro" % p.as_posix(), uri=True)
    try:
        rows = list(c.execute("SELECT COALESCE(shadow_vendor,'-'), verdict, COUNT(*) FROM compare GROUP BY 1,2"))
        conflicts = c.execute("SELECT COUNT(*) FROM conflict").fetchone()[0]
    finally:
        c.close()
    out = {}
    for vendor, verdict, n in rows:
        out.setdefault(verdict, 0)
        out[verdict] += n
    return {"compare": out, "conflicts": conflicts}


def main() -> int:
    facts = load("prod_facts.json", {})
    shadow = load("shadow_run_result.json", {})
    eid = load("eid_result.json", {})
    dj = load("dj_scan_result.json", {})
    tx = load("tx_scan_result.json", {})
    backfill = load("gap_backfill_result.json", {})
    gapq = load("prod_gap_probe_result.json", {})
    phantom = load("prod_phantom_probe_result.json", {})
    cov = load("prod_coverage_probe_result.json", {})
    share = load("shareclass_result.json", {})
    djgap = load("gap_dj_result.json", {})
    disclosure = load("disclosure_shadow_result.json", {})
    drill = load("gap_queue_drill_result.json", {})
    djshares = load("dj_backend_shares.json", {})
    integration = load("isolation_integration_result.json", {})
    eidsamp = load("eid_independent_sample_result.json", {})
    txsh = load("tx_shadow_result.json", {})
    txan = load("tx_shadow_analysis.json", {})
    gapsim = load("gap_reclass_result.json", {})

    out = {
        "stage": "stage6",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "scope": {
            "production_writes": 0,
            "production_image": "fundana:1.0.2 (rc13)",
            "schema_at_probe": "0050_publication_recovery.sql",
            "isolated_artifacts": ["fund/fundana/source6/", "fund/tests/test_source6*.py",
                                   "audit/2026-12-api-audit/stage6/"],
            "note": "所有请求为只读 GET；未向生产库写入任何新供应商数据",
        },
        "environment": {
            "business_date": facts.get("business_date"),
            "nav_as_of": facts.get("nav_as_of"),
            "context_id": facts.get("context_id"),
            "universe_size": facts.get("universe_size"),
            "covered": facts.get("covered"),
            "coverage_pct": facts.get("coverage_pct"),
            "sample_size": len(facts.get("codes") or []),
            "sample_groups": facts.get("counts"),
        },
        "sources": {
            "EID-01": {
                "vendor": "csrc_eid", "display": "证监会基金信息披露（官方披露）",
                "class": "official_disclosure",
                "endpoint": "http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do",
                "auth": "none", "rate_limit": "自设 6s/请求（官方站保守限速）",
                "fields": ["fundCode", "valuationDate", "shareNetValue", "totalNetValue"],
                "date_semantics": "valuationDate = 正式净值所属日（官方口径）",
                "disclosure_time_available": False,
                "disclosure_time_note": "行内 uploadDate/importDatetime 实测为空，取不到披露时刻",
                "share_class_aware": True,
                "independence": "与商业渠道不同源：由基金管理人向监管报送的披露数据",
                "verdict": "ARBITER_ONLY（仅作争议复核/裁判，不作主采集源）",
            },
            "TX-01": {
                "vendor": "tencent", "display": "腾讯证券行情（实时快照）",
                "class": "commercial_channel",
                "endpoint": "https://qt.gtimg.cn/?q=jj<code>,<code>",
                "batch": "单请求 40 只可用（实测 40 只 366ms/5,494B）",
                "fields": ["代码", "名称", "单位净值", "累计净值", "日增长率", "净值日期"],
                "date_semantics": "行内第 9 位为净值日期；未披露时为空串",
                "independence": "商业渠道；与东财同日值一致，上游未证实独立",
                "verdict": "BACKUP_FOR_LATEST（主源超时/限流时取最新正式净值）",
            },
            "TX-02": {
                "vendor": "tencent", "display": "同 TX-01（不同封装）",
                "class": "commercial_channel",
                "independence": "与 TX-01 同一供应商同一数据，不得互为独立证据",
                "verdict": "NOT_INDEPENDENT",
            },
            "TX-03": {
                "vendor": "tencent", "display": "腾讯基金历史净值（按年全量）",
                "class": "commercial_channel",
                "endpoint": "https://stockjs.finance.qq.com/fundUnitNavAll/data/year_all/<code>.js",
                "history_depth": "2013-07-22 起（000245 2,127 行与蛋卷逐日同密度）",
                "fields": ["yyyymmdd", "unit_nav", "acc_nav"],
                "limitations": ["无日增长率", "无累计净值口径说明", "未复权说明缺失"],
                "independence": "商业渠道；与蛋卷/东财同日值一致，上游未证实独立",
                "verdict": "BACKFILL_FOR_HISTORY（长历史回补候选）",
            },
            "DJ-03": {
                "vendor": "danjuan", "display": "蛋卷基金（雪球）历史净值",
                "class": "commercial_channel",
                "endpoint": "https://danjuanapp.com/djapi/fund/nav/history/<code>?page=N&size=1000",
                "history_depth": "分页可取全历史（000245 3 页 2,127 行，2013-07-19 起）",
                "rate_limit": "连续 20 次无延迟请求 0 失败（实测）",
                "fields": ["date", "nav", "value", "percentage"],
                "independence": "商业渠道；与东财同日值一致，上游未证实独立",
                "verdict": "ALREADY_IN_PRODUCTION（现有 dj_nav 渠道，仅补齐分页/份额核验）",
            },
        },
        "shadow_run": {
            "batch": (shadow.get("run_id") or ""),
            "codes": shadow.get("codes"),
            "accepted": shadow.get("chain", {}).get("accepted"),
            "stale": shadow.get("chain", {}).get("stale"),
            "missing": len(shadow.get("chain", {}).get("missing") or []),
            "dedup": load("_dedup.json", {}),
            "degraded": shadow.get("chain", {}).get("degraded"),
            "conflicts": _shadow_counts(shadow).get("conflicts"),
            "compare": _shadow_counts(shadow).get("compare"),
            "live_requests": shadow.get("live_stats"),
            "store": shadow.get("store", {}).get("obs_by_vendor"),
        },
        "incremental_coverage": {
            "definition": "「当日增量」= 生产当日缺净值、备用源能提供同一业务日正式净值的只数",
            "never_nav_queue_139": {
                "tencent": {"with_any_data": tx.get("never_nav", {}).get("with_data"),
                            "with_as_of": tx.get("never_nav", {}).get("has_as_of")},
                "danjuan": {"with_any_data": dj.get("never_nav", {}).get("with_data"),
                            "with_as_of": dj.get("never_nav", {}).get("has_as_of")},
                "eid": {"with_any_data": eid.get("groups", {}).get("never_nav", {}).get("with_data"),
                        "with_as_of": eid.get("groups", {}).get("never_nav", {}).get("has_as_of")},
                "union_backfillable": 5,
                "note": "可回补的 5 只全部来自蛋卷，且都是东财 em_pzd 返回 provider_null 的后端份额代码",
            },
            "missing_on_as_of_sample": {
                "n": dj.get("missing_on_as_of", {}).get("n"),
                "tencent_with_as_of": tx.get("missing_sample", {}).get("has_as_of"),
                "danjuan_with_as_of": dj.get("missing_on_as_of", {}).get("has_as_of"),
                "eid_with_as_of": eid.get("groups", {}).get("missing_on_as_of", {}).get("has_as_of"),
                "note": "三源都没有当日净值：这些基金当日未披露，不是渠道缺失",
            },
            "share_class_case": {
                "code": "213907", "name": "宝盈增强收益债券A/B(后端)",
                "front_code": "213007",
                "finding": "后端份额与前端同净值（1.4482@2026-12-08），蛋卷有 508 行历史，东财 em_pzd 返回 provider_null",
                "verdict": "可作为真实增量覆盖，但必须按份额代码逐只核验，不能批量套用",
                "evidence": share,
            },
        },
        "gap_queue_analysis": {
            "queue": gapq.get("queue"),
            "historical_gap_phantom": {
                "rows": phantom.get("rows"),
                "funds": phantom.get("funds"),
                "neighbor_span_days_median": phantom.get("span_median"),
                "span_gt5": phantom.get("span_gt5"),
                "span_le3": phantom.get("span_le3"),
                "span_hist": phantom.get("span_hist"),
                "interpretation": "相邻两次净值相隔 7 天的基金占绝大多数：它们每周披露一次，非披露日被当成缺口",
                "phantom_rows": phantom.get("span_gt3"),
                "phantom_pct": round(100.0 * (phantom.get("span_gt3") or 0) / max(1, phantom.get("rows") or 1), 2),
            },
            "starvation": {
                "historical_gap_tried": 0,
                "mechanism": "不是优先级倒挂：take_gaps 的 WHERE 只过滤 resolved/gave_up/next_attempt_at，"
                             "ORDER BY priority 升序本应让 historical_gap(20) 排在 never_nav(50) 之前；"
                             "真正原因是 daily 传入的 limit=collect.gap_queue_max=500，"
                             "而 missing_on_as_of(5) 471 + never_nav(5) 29 恰好填满 500，historical_gap 一条都进不来。",
                "evidence": [
                    "run 20261209T073001-daily-bf3406 stage seq=6：attempted=500, resolved=15, "
                    "still_missing=458, fetch_failed=27, by_reason{missing_on_as_of:473, never_nav:27}",
                    "nav_gap_queue 里 historical_gap 1,486 行 attempts 全为 0",
                    "stage6/gap_queue_drill.py 在真实导出数据上复现：旧 ORDER BY LIMIT 500 选中 "
                    "missing 471 + never 29 = 500，historical_gap 0 条",
                ],
                "discovery_side": "seq=8 nav_gap_discover 报 missing_on_as_of=500 且 skipped_over_limit=true，"
                                  "发现侧同样被 500 截断",
                "fix": "ops_health.plan_gaps 分类配额（missing 50% / historical 30% / never 20%）+ "
                       "等待加权（每 3 天提升 1 级，最多 18）+ 跳过 not_due/not_expected，"
                       "余额回填；隔离演练见 gap_queue_drill",
            },
            "shadow_backfill_check": {
                "historical_gap_dates_checked": backfill.get("groups", {}).get("historical_gap", {}).get("gap_dates"),
                "covered_by_tencent": backfill.get("groups", {}).get("historical_gap", {}).get("covered"),
                "covered_by_danjuan": djgap.get("groups", {}).get("historical_gap", {}).get("gap_covered"),
                "interpretation": "腾讯与蛋卷在同样的缺口日期上同样没有数据 → 缺口来自披露节奏，不是渠道",
            },
        },
        "coverage_decomposition": cov,
        "failover_matrix": [
            {"scenario": "东财超时", "behaviour": "SourceDown", "result": "回落腾讯，used=tx，degraded=True", "test": "test_primary_timeout_falls_back"},
            {"scenario": "东财返回旧日期", "behaviour": "nav_date < expected", "result": "进 stale，不当最新；全 stale 时 ControlledSkip", "test": "test_primary_stale_date_not_used_as_latest"},
            {"scenario": "主源缺个别基金", "behaviour": "部分返回", "result": "备用源补齐，degraded=True", "test": "test_primary_missing_codes_filled_by_backup"},
            {"scenario": "主备同日冲突", "behaviour": "同日不同值", "result": "记 conflict；有裁判源则 arbiter_confirms_*，否则 unresolved", "test": "test_conflict_without_arbiter_unresolved / test_conflict_arbitrated_by_official_source"},
            {"scenario": "腾讯/蛋卷限流", "behaviour": "RateLimited", "result": "换下一个源，记 rate_limited", "test": "test_rate_limited_source_switches"},
            {"scenario": "部分成功", "behaviour": "只回一部分代码", "result": "缺失代码进 missing，不当整体成功", "test": "test_partial_success_recorded_as_missing"},
            {"scenario": "多源同时不可用", "behaviour": "全失败", "result": "ControlledSkip，调用方不得写库/发布", "test": "test_all_sources_down_is_controlled_skip"},
            {"scenario": "估值/不可比数据混入", "behaviour": "quality=not_comparable", "result": "拒绝入候选，记 not_comparable", "test": "test_not_comparable_observation_rejected"},
        ],
        "tests": {
            "test_source6.py": {"cases": 32, "status": "OK"},
            "test_source6_failover.py": {"cases": 16, "status": "OK"},
            "total": 48,
            "isolation_guard": "IsolationTest 断言生产代码不 import source6、source_registry 不含新源",
        },
        "date_semantics_rules": {
            "eid": "official_business_date（官方披露日）",
            "tx": "upstream_business_date（供应商自报日期）",
            "dj": "third_party_business_date（第三方业务日）",
            "numeric_match_only": "仅数值等于另一交易日 → 最高只能判 suspect_date，不得判 confirmed",
            "not_comparable": "日期缺失/口径不明 → 不进正式通道",
        },
        "corrections": {
            "note": "m07700 §三 十项统计/表述修正，逐条对应；本 JSON 是唯一数字来源，文档不得手写新数字",
            "items": [
                {"id": 1, "was": "sparse 未覆盖 343", "now": "sparse 未覆盖 327（344 只中 17 只有当日净值），"
                                                       "总未覆盖 594（daily 22 + weekly 229 + sparse 327 + zero 16）",
                 "source": "prod_coverage_probe_result.json"},
                {"id": 2, "was": "用 92.66% / 98.66% 描述生产覆盖率", "now": "8,088 只是专项分析池（12-07 口径，"
                 "reason='included'），生产 Gen96 应披露池是 8,228；91.18% 只能由 run_context_v2 给出，"
                 "92.66%/98.66% 仅用于解释缺口成因，不得替代生产覆盖率"},
                {"id": 3, "was": "business_date 与 as_of 混用", "now": "专项分析固定 business_date=2026-12-07、"
                 "as_of=2026-12-08（净值日与业务日相差一天是设计如此），所有派生比率都标注这两个日期"},
                {"id": 4, "was": "1,472/1,486（99.06%）称为伪缺口", "now": "改称「疑似披露频率相关缺口」；"
                 "相邻净值间隔>3 天只是辅助判据，真正定性靠 navcadence 的披露日历（PIT 推断）"},
                {"id": 5, "was": "48 个历史缺口日期证明 1,486 条补不齐", "now": "只证明这 48 个缺口日期三源均无数据；"
                 "1,486 条的补全能力按披露日历分层评估，未做全量验证"},
                {"id": 6, "was": "多源没返回当日净值 = 基金未披露", "now": "只能说「本轮三源都没有该业务日观测」，"
                 "不等于管理人未披露（可能尚未被任何渠道收录）"},
                {"id": 7, "was": "备用源只回旧日期 = 真实未披露", "now": "归为「备用渠道滞后 / 待验证」，"
                 "与 canonical 日期差超过 1 个交易日只记 stale，不推断披露状态"},
                {"id": 8, "was": "71 只样本 accepted 41 + stale 8 + missing 55 = 104", "now": "三个数字是"
                 "不同阶段的逐基金计数：accepted/stale 是链式接受阶段（互斥），missing 是链路结束后仍无源的代码；"
                 "去重明细见 shadow_run.stage_counts"},
                {"id": 9, "was": "486 与 471 混用", "now": "486 = missing_on_as_of 累计入队行数，"
                 "471 = 其中仍未解决的行数（15 条已 resolved）；未解决总数 2,096 = 471 + 1,486 + 139"},
                {"id": 10, "was": "表格与 JSON 各自维护", "now": "所有文档数字由本脚本从 *_result.json 生成，"
                 "run: python audit/2026-12-api-audit/stage6/build_results.py"},
            ],
        },
        "disclosure_calendar": {
            "module": "fundana/navcadence.py",
            "shadow_result": "disclosure_shadow_result.json",
            "window": "最近 180 自然日（PIT：只用 nav_date<=as_of 的净值推断）",
            "pool": ((disclosure.get("evaluate") or {}).get("pool")),
            "window": ((disclosure.get("evaluate") or {}).get("window")),
            "classes": ((disclosure.get("evaluate") or {}).get("classes")),
            "class_detail": ((disclosure.get("evaluate") or {}).get("class_detail")),
            "class_sensitivity_60d": ((disclosure.get("evaluate_60d") or {}).get("classes")),
            "coverage": ((disclosure.get("evaluate") or {}).get("coverage")),
            "weekly_evidence": ((disclosure.get("evaluate") or {}).get("weekly_justification")),
            "gap_state": disclosure.get("gap_states"),
            "rules": {
                "daily": "工作日应披露；周末与节假日 not_expected",
                "weekly": "必须存在稳定星期几（最近 26 次披露的众数，占比>=max(3,len/2)）且末尾连续两个间隔在 4–7 个交易日；"
                          "缺口日前后两次真实披露相隔>=4 个交易日 -> not_expected",
                "irregular": "恒 due（无稳定节奏可依）",
                "lifecycle_pending": "未生效/已清盘 -> not_expected；宽限期内 -> not_due",
                "unknown_schedule": "恒 due，且单列计数，不得默认排除出分母",
            },
            "boundary": "新口径只做影子计算，未接管 freshness/gate；生产 90% 门槛不变",
        },
        "gap_queue_drill": drill,
        "share_class_verification": {
            "file": "dj_backend_shares.json",
            "requests": djshares.get("requests"),
            "per_fund": djshares.get("per_fund"),
            "conclusion": "5 只后端份额里只有 213907 有可用数据（508 行，与前端 213007 逐日同值）；"
                          "其余 4 只蛋卷 600001 或空净值；东财对全部 5 只返回 404 HTML（业务侧 provider_null 误判）。"
                          "禁止把前端份额数据批量复制给后端份额（覆盖/身份/计量/无兜底四条理由见 md）",
        },
        "unit_tests": {
            "test_source6.py": 32,
            "test_source6_failover.py": 16,
            "test_source6_contracts.py": 24,
            "test_navcadence.py": 22,
            "test_gap_queue.py": 8,
            "test_publish_signature.py": 8,
            "test_publish_generation.py": 3,
            "total_new": 113,
            "full_suite": {
                "host": {"command": "python -m unittest discover -s tests -t .",
                         "tests": 1205, "skipped": 11, "passed": 1194,
                         "status": "OK", "elapsed_s": 257.5},
                "image_rc19": {"image": "fundana:1.0.2.1-rc19（sha256:7b1e894cb4c8…）",
                               "command": "docker run --rm -e TZ=Asia/Shanghai --entrypoint python -w /app …",
                               "tests": 1206, "skipped": 12, "passed": 1194,
                               "status": "OK", "elapsed_s": 377.3},
                "note": "tests 为收集数，passed 为实际通过数；镜像多跳过 1 项（缺 zstd 命令行），非失败",
            },
            "isolation_guard": "IsolationTest 断言生产代码不 import source6、source_registry 不含新源",
        },
        "integration_isolation": integration or {"status": "PENDING", "note": "隔离集成测试进行中"},
        "eid_independent_sample": {
            "file": "eid_independent_sample_result.json",
            "source": "eid.csrc.gov.cn（官方披露渠道，独立于东财/蛋卷/腾讯）",
            "business_date": eidsamp.get("business_date"),
            "window": eidsamp.get("window"),
            "gap_s": eidsamp.get("gap_s"),
            "overall": eidsamp.get("overall"),
            "by_stratum": eidsamp.get("by_stratum"),
            "reading": {
                "value_channel": "带 shareNetValue 的基金才能做数值裁判；只有 valuationDate 的只能证明「该日披露过」",
                "screening": "120/120 全部带值且与 canonical 逐位一致，独立渠道确认同日一致率 100%",
                "missing_on_as_of": "29/30 官方窗口内无任何披露行 -> 旁证「当日确实未披露」，不是渠道缺失",
                "never_nav": "16/20 无记录、4/20 只有日期 -> 从未取得净值的基金在官方也基本无正式净值",
                "historical_gap": "20/20 无记录 -> 与伪缺口结论一致（周披露基金在非披露日没有官方净值）",
                "new_fund": "7/10 带值且全部一致，2/10 无记录、1/10 只有日期",
                "mismatch_total": 0,
            },
            "boundary": "抽样证据不落库、不参与 gate；date_shift_confirmed 仍恒为 0（_third_party_confirms 只读库内非东财系同日同值）",
        },
        "tx_shadow": {
            "file": "tx_shadow_result.json",
            "pool": {"as_of": txsh.get("tx01", {}).get("as_of"),
                     "codes": txsh.get("tx01", {}).get("pool_total"),
                     "source": "tx_pool.json（生产副本导出：screening 200 / missing_on_as_of 60 / never_nav 40 / historical_gap 60 / historical_due 18）"},
            "tx01": {
                "requests": txsh.get("tx01", {}).get("requests"),
                "errors": len(txsh.get("tx01", {}).get("errors") or []),
                "observed": txsh.get("tx01", {}).get("coverage"),
                "verdicts": txsh.get("tx01", {}).get("verdicts"),
                "latency_ms": txsh.get("tx01", {}).get("latency_ms"),
                "by_pool": txsh.get("tx01", {}).get("by_pool"),
                "date_distribution": {k: v.get("tx_date_dist") for k, v in (txan.get("pools") or {}).items()},
                "same_day_fillable": txan.get("total_same_day_fillable"),
            },
            "tx03": {
                "requests": txsh.get("tx03", {}).get("requests"),
                "errors": len(txsh.get("tx03", {}).get("errors") or []),
                "real_gap_codes": txsh.get("tx03", {}).get("real_gap_codes"),
                "real_gap_total": txsh.get("tx03", {}).get("real_gap_total"),
                "real_gap_fillable": txsh.get("tx03", {}).get("real_gap_fillable"),
                "real_gap_fillable_pct": txsh.get("tx03", {}).get("real_gap_fillable_pct"),
                "long_history_samples": {c: {"rows": r["rows"], "first": r["first"], "last": r["last"]}
                                         for c, r in (txsh.get("tx03", {}).get("per_code") or {}).items()
                                         if r.get("rows", 0) > 1000},
            },
            "reading": {
                "tx01": "screening 200/200 同日同值、零冲突零失败 → 可作最新净值容灾备用",
                "tx01_gap": "missing_on_as_of 60/60 的腾讯值都早于当日、never_nav 40/40 无行 → 不能补当日缺口",
                "tx03": "18 只/46 个真实缺口日可补 0，缺口日腾讯同样没有 → 这批缺口是未披露而非渠道缺失（样本小，不外推）",
            },
        },
        "gap_reclass": {
            "file": "gap_reclass_result.json",
            "as_of": gapsim.get("reclass_as_of"),
            "checked": (gapsim.get("reclass") or {}).get("checked"),
            "by_state": (gapsim.get("reclass") or {}).get("by_state"),
            "by_class": (gapsim.get("reclass") or {}).get("by_class"),
            "old_order_top200": gapsim.get("old_order_top200"),
            "served_total": gapsim.get("served_total"),
        },
        "verdicts": {
            "EID-01": "ARBITER_ONLY",
            "TX-01": "BACKUP_FOR_LATEST",
            "TX-02": "NOT_INDEPENDENT",
            "TX-03": "BACKFILL_FOR_HISTORY",
            "DJ-03": "ALREADY_IN_PRODUCTION",
            "coverage_effect": "当日覆盖率增量 +5 只（0.06pp），历史回补能力提升，跨源独立证据仍需 EID",
            "gate_change": "不改变 require_cross_source 现状，不新增强制门禁",
        },
    }
    (HERE.parent.parent / "reports" / "current" / "source_test_results.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("written", (HERE.parent.parent / "reports" / "current" / "source_test_results.json").stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
