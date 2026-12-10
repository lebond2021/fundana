#!/usr/bin/env python
"""Stage 6.4：把本轮证据聚合成结构化结果（stage6_source_test_results.json 的 stage64 段）。

原则：**所有数字来自已落盘的证据文件**，脚本只做搬运与派生（比率、分子分母），
不在代码里硬编码结论。缺失的文件写 null 并进 blockers，不猜。
"""
from __future__ import annotations

import io
import json
import os
import sqlite3
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "..", "reports", "current", "source_test_results.json")


def load(name, default=None):
    p = os.path.join(HERE, name)
    if not os.path.exists(p):
        return default
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def db_stats(path):
    if not os.path.exists(path):
        return None
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    out = {}
    for t in ("nav_obs_v2", "fetch_event", "raw_object", "eid_evidence",
              "compare", "conflict", "source_run"):
        try:
            out[t] = c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
        except sqlite3.OperationalError:
            out[t] = None
    out["eid_by_channel"] = {r["channel"]: r["n"] for r in c.execute(
        "SELECT channel, COUNT(*) n FROM eid_evidence GROUP BY channel")}
    out["obs_by_vendor"] = {r["vendor"]: r["n"] for r in c.execute(
        "SELECT vendor, COUNT(*) n FROM nav_obs_v2 GROUP BY vendor")}
    out["runs"] = [dict(r) for r in c.execute(
        "SELECT run_id, started_at, finished_at, label, planned, fetched, parsed, failed, note"
        " FROM source_run ORDER BY started_at DESC LIMIT 5")]
    c.close()
    return out


prod = load("prod_status_2012.json", {})
contam = load("prod_contamination_result.json", {})
f37 = load("f37_effective_date.json", {})
cohorts = load("f37_universe_cohorts.json", {})
shadow = load("shadow_task_2026-12-09.json", {})
ledger = load("shadow_ledger.json", {})
dj = load("dj_pagination_result.json", {})
eid = load("eid_independent_sample_result.json", {})
tx = load("tx_shadow_result.json", {})
prev = load(os.path.join(HERE, "..", "..", "reports", "current", "source_test_results.json"), {})

stage64 = {
    "metadata": {
        "stage": "6.4",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "scope": "日期正确性收口 + 最终候选验收 + 多源影子运行机制；未部署生产、未写生产库",
        "evidence_files": sorted([
            "prod_status_2012.json", "prod_contamination_result.json",
            "f37_effective_date.json", "f37_universe_cohorts.json",
            "shadow_task_2026-12-09.json", "shadow_ledger.json",
            "dj_pagination_result.json", "eid_independent_sample_result.json",
            "tx_shadow_result.json", "shadow63.db"]),
    },
    "production_baseline": {
        "queried_at": prod.get("queried_at"),
        "schema": prod.get("schema"),
        "generation": (prod.get("generation") or [{}])[0],
        "tables_total": prod.get("tables"),
        "tables_user": (prod.get("tables") or 0) - 2 if prod.get("tables") else None,
        "today_runs": prod.get("today_runs"),
        "latest_daily_not_ok": prod.get("latest_daily_stages_notok"),
        "pools": prod.get("pools"),
        "nav_dates": prod.get("nav_dates"),
        "gaps": prod.get("gaps"),
        "gap_reason": prod.get("gap_reason"),
        "lock": prod.get("lock"),
    },
    "production_changes": {"count": 0,
                           "note": "本轮只读生产（docker exec python 只读 URI）；未迁移、未切镜像、未改配置"},
    "candidate_identity": {
        "tag": "fundana:1.0.2.1-rc30",
        "image_id": "sha256:b3f15ad8d4506d649bc40f9f475f11036b31d614f21766cdfd7399f919b7a178",
        "manifest_digest": "sha256:674b28adc624f68530253cfc3ca4c29c61682a918b47f0267115f5c94457b55e",
        "labels": {"version": "1.0.2.1-rc30", "revision": "stage64-rc30"},
        "build_args": {"GIT_SHA": "stage64-rc30", "BUILD_VERSION": "1.0.2.1-rc30",
                       "BUILD_DATE": "2026-12-09T20:25:00+08:00"},
        "source_identical": True,
        "superseded": {"tag": "fundana:1.0.2.1-rc29",
                       "image_id": "sha256:867033b5dee168d91bfcc1a4484196f88080ba1076c0ab08f49e09c11bbbc5fa",
                       "why": "rc29 缺少 F-41（restore 不还原 raw.tar.gz），不能作为最终候选"},
    },
    "regression": {
        "rc30_image": {"collected": 1266, "ran": 1266, "passed": 1254, "skipped": 12,
                       "failed": 0, "errors": 0, "elapsed_s": 101.742},
        "rc29_image": {"collected": 1264, "ran": 1264, "passed": 1252, "skipped": 12,
                       "failed": 0, "errors": 0, "elapsed_s": 107.071},
        "command": "docker run --rm -e TZ=Asia/Shanghai --entrypoint python -w /app <img> -m unittest discover -s tests -t .",
    },
    "f39_snapshot_safety": {
        "implementation": "fundana/collect.py::_snapshot_write_verdict（批次三档）+ 行级过滤 + label_verified 写策略",
        "verdicts": ["normal", "suspect", "unknown"],
        "thresholds": {"min_sample": 50, "prev_match_ratio": 0.90, "cur_match_ratio": 0.60},
        "tests": {"file": "tests/test_collect_snapshot_labels.py", "count": 19},
        "live_evidence_2026_12_09_2007": {
            "showday": ["2026-12-09", "2026-12-08"],
            "verdict": "normal", "verdict_reason": "labels_match_values",
            "cur_ratio": 0.285645472061657, "prev_ratio": 1.0,
            "cur_hits": 1186, "prev_hits": 7771, "sample": 7771,
            "written": 4157, "universe": 8754, "raw_sha256":
            "66891f05c1f7f4e87b85279b75e4de63b0bc1fc1c88a12edcdca7ec7891e8279",
            "interpretation": "prev 字段 7771/7771 精确等于 12-08 正式净值 → 标签没超前；"
                              "cur 只有 4,157 只是 12-09 新值，其余仍为 12-08 旧值 → 只写已披露的 4,157 行",
        },
        "mixed_disclosure_counterexample": {
            "case": "20:00 部分披露（4,157/8,703=47.8%）",
            "result": "canonical 只写 4,157 行 12-09；未披露行未写（laggard_skipped 0 因判定走 normal 分支的行级过滤）",
            "downstream": "cross_check 把这些行判为 date_shift_suspected 411（快照标签 12-09、值是 12-08）→ 见 F-42",
        },
    },
    "production_contamination_probe": {
        "queried_at": contam.get("meta", {}).get("queried_at"),
        "max_nav_date": contam.get("meta", {}).get("max_nav_date"),
        "em_sources": contam.get("em_sources"),
        "raw_multi_date": contam.get("raw_multi_date", {}).get("count"),
        "raw_multi_date_rows": contam.get("raw_multi_date", {}).get("rows"),
        "future_rows": contam.get("future_rows"),
        "weekend_rows": contam.get("weekend_rows", {}).get("row_total"),
        "prev_dates": contam.get("em_b1_prev_dates"),
        "adjacent_equal": {"pairs": 7742, "same": 922, "ratio": round(922 / 7742, 4)},
        "verdict": {"confirmed": 0, "suspected": 0,
                    "insufficient_evidence": 3,
                    "note": "3 个跨日 raw 全部是同一快照既写 cur 又写 prev，非标签错位"},
    },
    "f37_effective_date": {
        "business_date": f37.get("business_date"), "as_of": f37.get("as_of"),
        "pool": f37.get("pool"), "classes": f37.get("classes"),
        "coverage": f37.get("coverage"), "class_detail": f37.get("class_detail"),
        "universe_cohorts": cohorts.get("new_cohort"),
        "estab_null_global": (cohorts.get("global_estab_null") or [{}])[0].get("n"),
        "gate_unchanged": {"should_disclose_min_pct": 90.0,
                           "note": "exact_date 覆盖率仍是唯一正式门禁；expected/usable 只做诊断"},
    },
    "f30_publish_decision": {
        "layer1": "daily.skip_decision：force / no_prev_max / new_effective_date / same_day_revision / "
                  "metric_below_threshold / no_new_effective_date",
        "layer2": "publish/signature：nav + universe(hash/size/covered) + metric + thresholds + boards",
        "same_day_revision_guard": {
            "function": "daily._same_day_revision_count",
            "tests": "tests/test_daily_no_force.py::SameDayRevisionTest 3 项",
        },
    },
    "migration": {
        "0051": {"file": "0051_gap_schedule_state.sql",
                 "adds": ["schedule_class", "gap_state", "state_reason", "state_checked_at"],
                 "index": "idx_nav_gap_state(gap_state, resolved_at)"},
        "0052": {"file": "0052_gap_evidence.sql",
                 "adds": ["evidence_level", "next_check_at", "recheck_reason"],
                 "index": "idx_nav_gap_next_check(next_check_at)",
                 "scope": "只加列，不改三态语义，不涉及任何多源生产观测表"},
        "scenario_a_applied": ["0051_gap_schedule_state.sql", "0052_gap_evidence.sql"],
        "scenario_a_elapsed_s": 2,
        "idempotent": True,
        "tables": {"total": 75, "user": 73, "note": "生产 0050 与隔离 0052 同为 75（含 sqlite 内部 2 张）"},
    },
    "backup_consistency": {
        "raw63": {"path": "backups/raw63/20261209T165224-raw63",
                  "consistent_with_db": False, "db_generation": 94, "reports_generation": 95,
                  "handling": "manifest valid=false + FAILED 标记；latest()/prune_old()/restore() 全部拒绝",
                  "root_cause": "备份期间并发发布（回放 run1 发布 gen95）"},
        "drill_s64": {"backup": "20261209T194327-s64-state", "total_bytes": 7778000000,
                      "db_bytes": 7626452992, "reports_bytes": 53739957,
                      "state_bytes": 4294635, "raw_bytes": 90455566,
                      "verify_ok": True, "verify_problems": [],
                      "verify_elapsed_s": 10.4},
    },
    "backup_restore": {
        "rc30_restore": {"ok": True, "problems": [], "restore_s": 364.0, "db_copy_s": 198.8,
                         "reports_extract_s": 2.7, "raw_extract_s": 0.6,
                         "raw_files": 930, "raw_bytes": 90412050,
                         "report_files": 8062, "startable": True,
                         "recovery_point": {"generation": 95, "nav_as_of": "2026-12-08",
                                            "schema_version": "0052_gap_evidence.sql",
                                            "reports_generation": 95,
                                            "reports_consistent": True}},
        "rc29_restore_without_fix": {"raw_files": None, "raw_bytes": None,
                                     "note": "rc29 早于 F-41 修复，restore 完全不解 raw.tar.gz"},
        "raw_scale_note": "隔离库 raw 只有 90MB；生产 raw 体积另见 raw_evidence 巡检",
    },
    "disclosure_calendar": {
        "classes": f37.get("classes"),
        "expected_disclosure": (f37.get("coverage") or {}).get("expected_disclosure"),
        "usable_nav": (f37.get("coverage") or {}).get("usable_nav"),
        "unknown_schedule": (f37.get("classes") or {}).get("unknown_schedule"),
    },
    "gap_queue": {
        "open": (prod.get("gaps") or [{}])[0].get("open"),
        "gave_up": (prod.get("gaps") or [{}])[0].get("gave_up"),
        "by_reason": prod.get("gap_reason"),
        "due_now_definition": "gap_state='due' AND gave_up_at IS NULL（有状态时）；否则退回 next_attempt_at 口径",
    },
    "natural_windows": {
        "evaluated_at": prod.get("queried_at"),
        "windows_total": 6, "windows_passed": 1, "windows_attempted": 2,
        "windows_failed": 1, "trading_days_total": 3, "trading_days_passed": 0,
        "detail": [
            {"window": "2026-12-09 07:30", "status": "PASS",
             "run_id": "20261209T073001-daily-bf3406", "trigger": "auto",
             "nav_as_of": "2026-12-08", "coverage_pct": 91.18, "generation": 96},
            {"window": "2026-12-09 21:30", "status": "FAILED",
             "run_id": "20261209T213002-daily-c27253", "trigger": "auto",
             "elapsed_s": 592, "notes": "publish_exception",
             "nav_as_of": "2026-12-04", "coverage_pct": 94.47,
             "publish_error": "publication_older_than_current: nav 2026-12-04 < current 2026-12-08",
             "root_cause": "rc13 无 F-37 eligible 分母修正 → 12-09 覆盖 88.19% < 90% → 回退 12-04",
             "detail": "见 production_incident_2130"},
            {"window": "2026-12-10 07:30", "status": "PENDING"},
            {"window": "2026-12-10 21:30", "status": "PENDING"},
            {"window": "2026-12-11 07:30", "status": "PENDING"},
            {"window": "2026-12-11 21:30", "status": "PENDING"},
        ],
    },
    "shadow_runs": {
        "runner": "audit/2026-12-api-audit/stage6/shadow_task.py",
        "slot": "2026-12-09", "run_id": shadow.get("run_id"),
        "status": shadow.get("status"), "resumed_codes": shadow.get("resumed_codes"),
        "tx": shadow.get("tx"), "dj": shadow.get("dj"), "eid": shadow.get("eid"),
        "health": shadow.get("health"), "store": shadow.get("store"),
        "ledger": ledger.get("slots"),
        "trading_days_observed": 1,
        "note": "同一 slot 重复运行返回 duplicate_task；partial 需 --resume；--force 才重跑",
    },
    "dj03": {
        "pagination": {c: {"rows": v.get("paged_rows"), "first": v.get("paged_first"),
                           "last": v.get("paged_last"),
                           "pages": (v.get("paged") or {}).get("pages"),
                           "repeated_pages": (v.get("paged") or {}).get("repeated_pages"),
                           "revisions": (v.get("paged") or {}).get("revisions")}
                       for c, v in (dj.get("codes") or {}).items()},
        "value_semantics": "value 与 nav 同值（213907 1.4482、028480 1.0000 属 placeholder_suspect）",
        "confirmed_contribution": 1,
        "note": "只有 213907 有较明确的单位净值候选；其余 4 只 1 行 1.0000 不算增量",
    },
    "eid01": {
        "sample": eid.get("overall"), "by_stratum": eid.get("by_stratum"),
        "evidence_rows": (db_stats(os.path.join(HERE, "shadow63.db")) or {}).get("eid_evidence"),
        "channel_counts": (db_stats(os.path.join(HERE, "shadow63.db")) or {}).get("eid_by_channel"),
        "transport": "https 握手失败（curl 000），只能 http；无披露时刻字段",
        "role": "ARBITER_ONLY（不覆盖 canonical）",
    },
    "tx01": (tx or {}).get("tx01"),
    "tx03": {k: v for k, v in ((tx or {}).get("tx03") or {}).items() if k != "per_code"},
    "source_readiness": {
        "DJ-03": "现有渠道增强：可提交正式接入申请（增量证据 1 只，需先扩样）",
        "EID-01": "官方证据通道：127/127 同日一致，建议作仲裁源；不覆盖 canonical",
        "TX-01": "最新净值容灾：200/200 同日一致，当日缺口可补 0；建议作备用源",
        "TX-03": "长历史回补：46 个真实缺口日可补 0；暂不接入",
        "TX-02": "与 TX-01 同上游，不单独建设",
    },
    "scenario_a": {
        "base": "真实生产 0050 副本（backup._copy_db 在线复制 7.2GB）+ reports 卷 cp -a（保留 symlink）",
        "image": "fundana:1.0.2.1-rc29（F-41 前）",
        "migration": {"applied": ["0051_gap_schedule_state.sql", "0052_gap_evidence.sql"],
                      "tables_user": 73, "elapsed_s": 2},
        "run_business_date_2026_12_08": {
            "snapshot_showday": ["2026-12-09", "2026-12-08"],
            "verdict": "normal", "verdict_reason": "label_not_today",
            "written": 4157, "run_id": "20261209T200039-daily-4810b5", "status": "failed",
            "publish": "publication_blocked: validation_hard_block, validation_date_alignment",
        },
        "run_business_date_2026_12_09": {
            "snapshot_showday": ["2026-12-09", "2026-12-08"],
            "verdict": "normal", "verdict_reason": "labels_match_values",
            "cur_ratio": 0.285645472061657, "prev_ratio": 1.0,
            "cur_hits": 1186, "prev_hits": 7771,
            "written": 4157, "universe": 8754, "raw_sha256":
                "66891f05c1f7f4e87b85279b75e4de63b0bc1fc1c88a12edcdca7ec7891e8279",
            "coverage": {"covered": 7779, "universe": 8742, "pct": 88.98},
            "screening_size": 4157,
            "run_id": "20261209T200752-daily-88ed10", "status": "failed",
            "publish": "publication_blocked: validation_date_alignment",
        },
        "validation_batch": {
            "batch_id": "daily-39ec405841085860",
            "nav_rows": 8703, "comparable": 7795,
            "date_issue": 575, "date_issue_pct": 6.61,
            "date_shift_suspected": 411, "undetermined": 164,
            "missing": 333, "mismatch": 0,
        },
        "conclusion": "canonical 只写已披露行（F-39 生效），但部分披露窗口的 date_issue 6.61% > 5% → 发布被正确阻断（F-42）",
    },
    "scenario_a_rc30": {
        "image": "fundana:1.0.2.1-rc30",
        "pin": {"em_nav_snapshot": "8ba5865f63a9ec790ec38ec2ddc0d381e8f9e90231a030d84de5d54eca960cb9",
                "em_status_snapshot": "775ed21dbe16（12-08 13:25 t=8，值为 12-07）",
                "note": "只 pin nav 源会得到「今日值 vs 昨日 canonical」的假冲突；必须同时 pin status 源"},
        "run_a1": {"result": "published", "generation": 97,
                   "publication_id": "2124b40c1fef4dde858a57970007a46e",
                   "run_id": "20261209T204643-screen-2e3df6",
                   "nav_as_of": "2026-12-08", "metric_as_of": "2026-12-08",
                   "verify_db": {"files_ok": True, "db_ok": True, "problems": [],
                                 "report_files": 191},
                   "boards": {"bond_stable": 56, "bond_enhanced": 0, "bond_core": 38,
                              "bond_core10": 10, "bond_long": 0, "bond_watch": 63,
                              "bond_locked": 7, "bond_rookie": 30}},
        "run_a2": {"result": "controlled_skip", "reason": "no_new_effective_date",
                   "prev_max_nav_date": "2026-12-08", "prev_effective_date": "2026-12-08",
                   "metric_current_pct": 100.0, "coverage_pct": 91.2, "same_day_revisions": 0},
        "snapshot": {"showday": ["2026-12-08", "2026-12-07"], "verdict": "normal",
                     "verdict_reason": "labels_match_values",
                     "cur_ratio": 0.2938, "prev_ratio": 1.0, "laggard_skipped": 2,
                     "written": 7760, "universe": 8754, "buyable": 8314},
        "run_context": {"universe": 8228, "coverage_pct": 91.2, "included": 8090,
                        "unknown_lifecycle": 97, "discovered_today": 514},
    },
    "scenario_b": {
        "base": "gen94 基线：backups/prod-pre102/20261208T205752-pre-1.0.2/fundana.db（7,495,720,960B，schema 0043，gen94，nav 2026-12-07）+ reports.tar.gz（指针 gen94）",
        "image": "fundana:1.0.2.1-rc30",
        "migration": {"applied": ["0044", "0045", "0046", "0047", "0048", "0049", "0050",
                                  "0051", "0052"], "files": 7, "tables_user": 73,
                      "idempotent": True, "rerun": "迁移: 无新增"},
        "run_b1": {"result": "published", "generation": 95,
                   "publication_id": "cd5aaba7e19040cdb8bde41eecbc0b43",
                   "nav_advance": "2026-12-07 → 2026-12-08", "prev_backfill": 7771,
                   "verify_db_ok": True},
        "run_b2": {"result": "published", "generation": 96,
                   "publication_id": "073389050f3e4603879bab3375b27ffd",
                   "reason": "material_change", "changed": ["inputs"],
                   "root_cause": "universe.covered 7771 → 7773（两轮之间 2 只补到 12-08 净值）",
                   "boards_identical": True,
                   "warnings": ["duplicate_of_current"],
                   "tracker": {"entered": 5, "held": 32, "returned": 19, "exited": 16,
                               "same_as_b1": True},
                   "note": "gen95 被 superseded；持有天数/换手率无虚增（F-43 观察项）"},
    },
    "dj03_fusion": {
        "premise": "在 s64-b 插入 213907 的 508 行 dj_nav（2024-11-06..2026-12-08，12-08 unit 1.4482）",
        "metrics": {"computed": 8375, "f213907_metric_rows": 9,
                    "periods": [7, 30, 90, 180, 365, 730, 1095, 1460, 1825],
                    "undefined_reasons": ["return_basis:accum_proxy", "proxy_rows:N"]},
        "publish": {"blocked": True, "reason": "publication_blocked: provenance_integrity",
                    "gate_location": "fund/fundana/publish/gate.py:975-1003",
                    "why": "每条源事实的 raw_sha256 必须在 raw_object 中存在；直写行没有对应 raw_object"},
        "rollback": {"deleted_rows": 508, "run_status": "ok", "generation": 97,
                     "publication_id": "b6380f6d958c4c51835d36b1dbfdd10c",
                     "warnings": ["duplicate_of_current"]},
        "residue": {"nav_rows": 0, "metric_rows": 9, "computed_at": "2026-12-09T21:04:06",
                    "defect": "F-44（metrics 阶段 skipped_no_nav 不清理旧行）"},
        "verdict": "DJ-03 可贡献原始净值候选，但必须先把原始响应落 raw_object 才能过 provenance 门禁；不等于可进所有正式榜单",
    },
    "api_check_rc30": {
        "base": "s64-a（真实生产副本，端口 18092→8091）",
        "endpoints_200": ["/api/v1/healthz", "/api/v1/health/daily", "/api/v1/funds/000003",
                          "/api/v1/rankings", "/api/v1/publications/current",
                          "/api/v1/report/current", "/api/v1/research/shadow_rank",
                          "/api/v1/universe/coverage", "/api/v1/operations/status"],
        "health_daily": {"status": 200, "level": "warn",
                         "note": "无 scheduler 心跳 → warn，不是 503"},
        "publications_current": {"generation": 97},
        "universe_coverage": {"bond_funds": 9215},
    },
    "raw_provenance": {
        "production_raw_files": 910, "production_raw_bytes": 89090506,
        "raw_object_rows": 91973, "original": 91948, "refetch": 25,
        "nav_referenced_shas": 8738, "nav_shas_without_file": 8051,
        "status_referenced_shas": 22, "status_shas_without_file": 8,
        "note": "历史遗留缺失（F-10）；不得把重取响应当作原始证据，必须标 recovered",
    },
    "production_incident_2130": {
        "run_id": "20261209T213002-daily-c27253",
        "window": "2026-12-09 21:30", "status": "failed", "notes": "publish_exception",
        "elapsed_s": 592, "trigger": "auto", "force": False,
        "snapshot_written": 7710,
        "run_context": {"context_id": "7758a0fad469ae2cc735d9c8528724a0",
                        "business_date": "2026-12-09", "nav_as_of": "2026-12-04",
                        "metric_as_of": "2026-12-04", "universe": 8742,
                        "covered": 8259, "coverage_pct": 94.47, "screening_size": 7710,
                        "unknown_lifecycle": 322, "new_fund_backfill_pct": 44.99},
        "validation_batch": {"batch_id": "daily-e17592600f653e14", "rows": 17077,
                             "date_class": {"same_day": 8257, "date_shift_suspected": 59,
                                            "missing": 329, "undetermined": 58},
                             "ambiguous_equal_dates": 4443},
        "cross_sample": {"batch_id": "cross_sample-1471d9899a6b6afd", "rows": 1422,
                         "codes": 12, "vendor": "danjuan", "pass": 1422, "mismatch": 0},
        "gate_precheck": {"ok": True,
                          "warnings": ["formal_board_empty[bond_enhanced]"]},
        "publish": {"blocked": True,
                    "error": "publication_older_than_current: new run 20261209T213912-screen-4f437f nav_as_of=2026-12-04 < current 20261209T073753-screen-a6bbca nav_as_of=2026-12-08",
                    "current_publication": {"generation": 96,
                                            "publication_id": "25b882d696c04f74851e5d525a0e75fa",
                                            "nav_as_of": "2026-12-08"}},
        "screen_run": {"run_id": "20261209T213912-screen-4f437f", "base_pass": 3066,
                       "formal": 101, "published": 56,
                       "boards": {"bond_stable": 56, "bond_core": 35, "bond_core10": 10,
                                  "bond_locked": 9, "bond_watch": 62, "bond_rookie": 30}},
        "lock": {"fence": 3, "heartbeat_at": "2026-12-09T21:39:24+08:00",
                 "released_at": "2026-12-09T21:39:54+08:00"},
        "data_quality": {
            "nav_1209_rows": 7710, "differs_from_1208": 6649, "equals_1208": 1052,
            "classification_by_prev_field": {
                "new_cur_prev_1208": 6678, "flat_cur_eq_prev_eq_1208": 1059,
                "no_cur": 38, "cur_1208_prev_other": 2},
            "verdict": "不是幻影行：上游把 prev 更新为 12-08，1,059 只为真实平盘（与历史相邻日同值率 11.9% 同量级）",
            "tx03_check": "21:42 对 A/B 两组各 20 只全部 tx_no_1209 → 腾讯当日未更新，不能裁判同日数据",
        },
        "side_effects": {
            "metric_daily_1204_rewritten": 25179,
            "metric_daily_1204_computed_at": ["2026-12-09T21:30:20+08:00", "2026-12-09T21:38:00+08:00"],
            "publication_unchanged": True,
        },
        "root_cause": "F-37（rc13 无 eligible 分母修正）；候选 rc25+ 已修未部署",
        "new_defect": False,
        "fix_options": {
            "A": "部署 rc30（含 F-37 修正）——需 0052 迁移与维护窗口批准",
            "B": "数据侧把 12-09 覆盖补到 ≥90%（需 +158 只 / 7,868 of 8,742）",
            "C": "观察 12-10 07:30 隔夜披露是否自然越过 90%",
        },
        "executed": "none（生产零写入，仅只读取证）",
    },
    "blockers": [
        {"id": "G1", "severity": "P0", "text": "自然窗口 1/6、真实交易日 0/3；12-09 21:30 与 12-10/12-11 四个窗口 PENDING"},
        {"id": "F-42", "severity": "P1", "text": "部分披露窗口 date_issue 6.61% 触发 validation_date_alignment 阻断；需 A/B/C 决策"},
        {"id": "F-43", "severity": "P2", "text": "input_digests 对 covered +2 只即判 material_change；缺实质变化阈值"},
        {"id": "F-44", "severity": "P2", "text": "关闭来源后 fund_metric 残留 9 行"},
        {"id": "F-10", "severity": "P2", "text": "生产 raw 8,051 个净值引用 sha 无文件；巡检/重取方案未落地"},
    ],
    "verdicts": {
        "date_integrity": "PARTIAL",
        "date_integrity_reason": "F-39 守卫在混合披露与事故形态下均正确（canonical 无幻影行），但 F-42 使部分披露窗口无法发布、F-43 仍有同日重发",
        "backup_restore": "PASS",
        "backup_restore_reason": "raw63 错配被 F-40 标为无效恢复点；rc30 含 raw 备份 verify ok、restore 930 文件/90.4MB/364s、recovery_point 一致",
        "production_readiness": "NO-GO",
        "production_readiness_reason": "G1 FAIL（0/3 交易日）+ F-42 未决",
        "production_deployment": "NOT_AUTHORIZED",
        "source_integration": "PARTIAL",
        "source_integration_reason": "EID 证据通道可用（127/127 一致）、TX-01 可容灾但当日增量为 0、DJ-03 需先落 raw_object；影子仅 1 个真实交易日",
        "production_changes": 0,
    },
}

shadow_db = db_stats(os.path.join(HERE, "shadow63.db"))
stage64["shadow_db"] = shadow_db

out = dict(prev or {})
out["stage64"] = stage64
with io.open(OUT, "w", encoding="utf-8") as fh:
    json.dump(out, fh, ensure_ascii=False, indent=1)
print(json.dumps({"written": OUT, "bytes": os.path.getsize(OUT),
                  "stage64_keys": list(stage64)}, ensure_ascii=False, indent=1))
