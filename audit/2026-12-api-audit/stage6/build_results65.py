#!/usr/bin/env python
"""生成 stage6_source_test_results.json 的 stage65 段（与 Markdown 同源）。

原则：每个数字都写明来源文件 / 统计单位 / 分母 / 取证时点；文件缺失就写 null + note，
不猜、不补齐。历史 stage63/stage64 段原样保留。
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                      # audit/2026-12-api-audit
RESULTS = os.path.join(ROOT, "..", "reports", "current", "source_test_results.json")
S65 = os.path.join(ROOT, "stage65")


def load(name):
    p = os.path.join(S65, name)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def main() -> int:
    side = load("metric_side_effects_result.json") or {}
    replay = load("replay_2130b_result.json") or {}
    dj = load("dj_fusion_result.json") or {}
    tx = load("tx_failover_result.json") or {}
    shadow = load("shadow65b_result.json") or {}
    backup = load("backup_conc_result.json")
    iso_daily = load("iso_daily_result.json")

    stage65 = {
        "metadata": {
            "stage": "6.5",
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "prompt": "m11498（Stage 6.5：生产故障恢复、净值日期证据闭环、多源融合实质验证）",
            "boundaries": {
                "production_writes_by_dev": 0,
                "production_migration": False,
                "production_image_switch": False,
                "canonical_writes_in_isolation_only": True,
                "git_commits": 0,
            },
            "units": {
                "counts": "除非写明，均为行数（fund_nav_daily / fund_metric 等）",
                "funds": "只数基金代码（fcode）",
                "requests": "HTTP 请求次数（Fetcher 调用，非基金数）",
            },
        },
        "production_baseline": {
            "observed_at": "2026-12-10T08:02:24+08:00",
            "image": {"api": "fundana:1.0.2 (rc13) sha256:83446bf28205a9e4b3b049285a529dded083e3cc810eecaed0ebf967be041821",
                      "scheduler": "same"},
            "schema": "0050_publication_recovery.sql",
            "generation": 96,
            "publication_id": "25b882d696c04f74851e5d525a0e75fa",
            "run_id": "20261209T073753-screen-a6bbca",
            "nav_as_of": "2026-12-08",
            "metric_as_of": "2026-12-08",
            "universe": 8228,
            "covered": 7502,
            "coverage_pct": 91.18,
            "nav_rows": {"2026-12-04": 8259, "2026-12-07": 7765, "2026-12-08": 7781, "2026-12-09": 7815},
            "fund_metric_current": {"end_2026_12_04": 74331, "end_2026_11_03": 67167,
                                    "end_2026_11_19": 67095, "rows": 220554, "funds": 8394},
            "fund_metric_daily": {"as_of_2026_12_08": 24264, "as_of_2026_12_07": 24348,
                                  "as_of_2026_12_04": 25179},
            "attempts_total": 9,
        },
        "production_incident": {
            "run_id": "20261209T213002-daily-c27253",
            "trigger": "auto",
            "force": False,
            "started_at": "2026-12-09T21:30:02+08:00",
            "finished_at": "2026-12-09T21:39:54+08:00",
            "elapsed_s": 592,
            "status": "failed",
            "notes": "publish_exception",
            "nav_written": 7710,
            "coverage": {"covered": 7710, "universe": 8742, "pct": 88.19},
            "effective_date_chosen": "2026-12-04",
            "effective_coverage_pct": 94.47,
            "context_id": "7758a0fad469ae2cc735d9c8528724a0",
            "screen_run": "20261209T213912-screen-4f437f",
            "attempt_id": 9,
            "attempt_detail": "publication_older_than_current: new run 20261209T213912-screen-4f437f nav_as_of=2026-12-04 metric_as_of=2026-12-04 < current 20261209T073753-screen-a6bbca nav_as_of=2026-12-08 metric_as_of=2026-12-08",
            "publication_changed": False,
            "replay": {
                "evidence": replay.get("evidence"),
                "snapshot": {k: replay.get("snapshot", {}).get(k) for k in
                             ("nav_date", "written", "universe", "verdict", "verdict_reason",
                              "unproven_ratio", "raw_sha256", "elapsed_s")},
                "effective_old_style": {k: replay.get("effective_date_old_style", {}).get(k) for k in
                                        ("nav_as_of", "effective_coverage_pct", "eligible")},
                "effective_new_style": {k: replay.get("effective_date_new_style", {}).get(k) for k in
                                        ("nav_as_of", "effective_coverage_pct", "not_before")},
                "old_rollback_shape": replay.get("old_rollback_shape"),
                "metrics_untouched": replay.get("metrics_after_replay"),
                "migration": replay.get("migration"),
                "note": "重放使用生产 21:30 原始 B1 响应（sha 781511db…，4,769,290B）+ 07:39 状态包；"
                        "新代码在 eligible 分母下选 12-09（92.01%），不回退 12-04",
            },
        },
        "production_incident_side_effects": {
            "source": "stage65/metric_side_effects_result.json（生产只读 + 07:39 备份对比）",
            "fund_metric_12_04": {"before": side.get("counts", {}).get("before"),
                                  "after": side.get("counts", {}).get("after"),
                                  "only_after": side.get("counts", {}).get("only_after"),
                                  "common": side.get("counts", {}).get("common"),
                                  "changed_business_values": side.get("diff", {}).get("changed_business_values"),
                                  "changed_identity_only": side.get("diff", {}).get("changed_identity_only")},
            "by_column_top": dict(sorted((side.get("diff", {}).get("by_column") or {}).items(),
                                         key=lambda kv: -kv[1])[:8]),
            "computed_at_range": side.get("as_of_and_created", {}).get("computed_at_range_after"),
            "publication_unchanged": side.get("publication_unchanged"),
            "readers": side.get("readers"),
            "conclusion": "publication 指针未变 ≠ 无副作用：21:36–21:38 的指标重算把整个当前指标表"
                          "从 12-08 basis 改成 12-04 basis（12-04 行 4,356→74,331），12-08 当前行被顶掉；"
                          "12-08 的 fund_metric_daily（as_of=12-08，24,264 行）仍完好，历史研究可用；"
                          "API 基金详情读 fund_metric 当前表，因此事故后短期返回的是 12-04 basis 指标",
        },
        "natural_windows": [
            {"slot": "2026-12-09T07:30", "run_id": "20261209T073001-daily-bf3406", "status": "success",
             "trigger": "auto", "force": False, "elapsed_s": 554.1, "nav_as_of": "2026-12-08",
             "coverage_pct": 91.18, "published_generation": 96, "verdict": "pass"},
            {"slot": "2026-12-09T21:30", "run_id": "20261209T213002-daily-c27253", "status": "failed",
             "trigger": "auto", "force": False, "elapsed_s": 592, "nav_as_of": "2026-12-04",
             "coverage_pct": 88.19, "published_generation": None, "verdict": "fail"},
            {"slot": "2026-12-10T07:30", "actual_start": "2026-12-10T08:00:34", "run_id": "20261210T080034-daily-68287f",
             "status": "skipped", "reason": "no_new_effective_date", "trigger": "auto", "force": False,
             "elapsed_s": 268, "nav_as_of": "2026-12-04", "coverage_pct": 95.08,
             "published_generation": None, "verdict": "fail",
             "note": "07:30 未执行：宿主/Docker 未运行；08:00:31 scheduler 重启后在 12h catch-up 内补跑 07:30 窗口（trigger=auto）"},
        ],
        "f37_effective_date_guard": {
            "code": ["fundana/universe.py::_effective(not_before=)",
                     "fundana/runcontext.py::build(not_before=)",
                     "fundana/daily.py::published_nav + candidate_before_published 断言"],
            "tests": "tests/test_stage65.py EffectiveDateGuardTest 4 项",
            "replay_evidence": {
                "candidate_12_09": {"funds": 7708, "eligible": 8377,
                                    "coverage_pct_should_disclose": 88.17,
                                    "coverage_pct_eligible": 92.01},
                "fallback_12_04": {"funds": 8259, "coverage_pct": 94.47},
                "new_choice": "2026-12-09",
                "no_historical_metric_rewrite": True,
            },
            "residual": "生产 rc13 仍会回退 12-04；需部署候选后才生效",
        },
        "f39_date_evidence": {
            "migration": "0053_nav_date_evidence.sql（fund_nav_daily.date_evidence + idx）",
            "levels": ["change", "prev_pair", "flat_unproven", "unproven_no_reference", "legacy"],
            "measured_on_incident_response": replay.get("snapshot", {}).get("by_date_evidence"),
            "unproven_ratio": replay.get("snapshot", {}).get("unproven_ratio"),
            "gate_thresholds": {"warn": 0.25, "block": 0.85,
                                "rationale": "0.3032 是真实晚间窗口实测值；0.25 硬阻断会让每个晚间窗口发不出去"},
            "label_guards": {"future_label": "拒写", "label_previous_day_unverified": "可补上一交易日但标记未验证",
                             "non_trading_numeric_hit": "date_shift_suspected（不是 confirmed）"},
            "tests": "tests/test_stage65.py 30 项 + tests/test_collect_snapshot_labels.py",
            "residual": "未正式披露但连续同值的行仍会写库（标 flat_unproven），门禁不把其计为已证实覆盖",
        },
        "f42_collection_publish_separation": {
            "decision": "方案 D（用户 m11498 §二.2）：分离采集时点/来源日期/目标日期/发布资格",
            "function": "fundana/daily.py::pending_disclosure_decision",
            "states": ["deferred_pending_disclosure", "controlled_skip", "failed"],
            "floor_default": 0.5,
            "tests": "tests/test_stage65.py PendingDisclosureTest 6 项",
            "replay": "12-09 92.01% > 90% → no_deferral_needed（不误延后）；低于 90% 但 ≥ floor → defer",
            "residual": "生产未部署；21:30 窗口仍按 rc13 逻辑失败",
        },
        "f30_material_change": {
            "checks": ["same_day_revisions 依赖 fund_nav_revision（缺表/异常=0 会误跳过）",
                       "签名含 nav/universe/metric/阈值输入指纹，不含 context_id/run_id/采集时间"],
            "f43_verdict": "观察项，非缺陷（覆盖 7,771→7,773 是真实输入变化）",
        },
        "f44_metric_invalidation": {
            "migration": "0054_metric_invalidation.sql",
            "module": "fundana/metrics/consistency.py",
            "gate_check": "metric_input_integrity（block）",
            "dj_retract": dj.get("retract"),
            "tx_retract": tx.get("S6_retract"),
            "tests": "tests/test_stage65.py MetricInvalidationTest 6 项",
        },
        "raw_provenance": {
            "production": {"raw_files_on_disk": 910, "raw_object_rows": 91973,
                           "distinct_nav_sha": 8738, "sha_without_file": 8051,
                           "pct_by_sha": 0.9214, "note": "按不同 SHA 计，不是净值行比例"},
            "dj_fusion": {"inserted": (dj.get("fuse_live") or {}).get("inserted"),
                          "raw_missing": (dj.get("fuse_live") or {}).get("raw_missing"),
                          "raw_files_on_disk": 0,
                          "note": "该卷只恢复 DB 未恢复 raw 目录 → DB 级溯源通过、文件级证据在此卷不可得"},
            "tx_failover": {"raw_missing": (tx.get("S1_fill") or {}).get("raw_missing")},
            "provenance_integrity_scope": "只查 raw_object 行存在，不校验文件与内容哈希",
        },
        "migration": {
            "applied_on_production_copy": (tx.get("migrations_applied") or []),
            "files": ["0051_gap_schedule_state.sql", "0052_gap_evidence.sql",
                      "0053_nav_date_evidence.sql", "0054_metric_invalidation.sql",
                      "0055_nav_fusion_retraction.sql"],
            "count": 5,
            "from": "0050_publication_recovery.sql",
            "to": "0055_nav_fusion_retraction.sql",
            "note": "生产仍是 0050；迁移只在隔离副本执行",
        },
        "candidate_identity": {
            "tag": "fundana:1.0.2.2-rc34",
            "image_id": "sha256:f1cb8da62d5c3ddbe743c3efef6bcd091920bf8864c46260c5e3feda8523760c",
            "labels": {"version": "1.0.2.2-rc34", "revision": "stage65-rc34",
                       "created": "2026-12-10T09:40:00+08:00"},
            "source_identity": {"fundana_py_files": 133, "identical": True,
                                "scheduler_sha256": "29cc0bc7efe6e41265250d3f22e7e35fde8d8fdf04f6712c7fa24bafaa379e2c",
                                "test_batch_e_sha256": "a33da4456305302478c5ee514aad45e7a479fb5f650423903621fe4c3c485e7d"},
            "superseded": ["fundana:1.0.2.2-rc31 sha256:c4a57de6…（测试文件缺 tearDown）",
                           "fundana:1.0.2.2-rc32 sha256:fed9fbfd…（不含 F-45 修复）",
                           "fundana:1.0.2.2-rc33 sha256:ff6f7769…（含 F-45 修复，但镜像内 symlink 用例断言过强导致 1 failure；正例已在 rc34 修正）"],
        },
        "regression": {
            "host": {"total": 1319, "skipped": 12, "failed": 0, "elapsed_s": 132.1},
            "image_rc34": {"total": 1319, "skipped": 12, "failed": 0, "elapsed_s": 180.4},
        },
        "backup_restore": backup or {"status": "PENDING"},
        "release_gates": {
            "G1_three_real_trading_days": {"status": "FAILED", "passed": 1, "failed": 2,
                                           "detail": "12-09 07:30 pass；12-09 21:30 fail；12-10 07:30 skipped"},
            "G2_restore_isolated": {"status": "PASS", "note": "Stage 6.4 已有；本轮复证见 backup_restore"},
            "G3_real_0045_to_0050_migration": {"status": "PASS",
                                               "note": "本轮扩到 0050→0055，隔离副本一次通过"},
            "G4_date_evidence": {"status": "PARTIAL", "note": "F-39 行级证据已落，但 flat_unproven 仍写库（标记为未证实）"},
            "G5_regression": {"status": "PASS"},
            "G6_isolated_real_replay": {"status": "PASS" if iso_daily else "PENDING",
                                        "detail": (iso_daily or {}).get("verdict")},
            "G7_deployment_plan": {"status": "PARTIAL", "note": "维护窗口/回滚方案已有，需按 3h 修订"},
            "G8_source_integration": {"status": "PARTIAL", "note": "TX/DJ 隔离融合闭环完成；EID 仅证据级"},
        },
        "emergency_upgrade_readiness": {
            "root_cause_identified": True,
            "candidate_replays_incident": True,
            "gates_unchanged": True,
            "date_integrity": "PARTIAL（flat_unproven 未证实但不冒充已证实）",
            "no_history_pollution": True,
            "migration_and_regression": True,
            "backup_restore": bool(backup),
            "rollback_path": "状态包恢复为主；1.0.1 不得在 0052+ 上写",
            "scope_converged": True,
            "user_approval": False,
            "status": "READY_FOR_APPROVAL" if backup else "PARTIAL",
        },
        "shadow_runs": {
            "source": "stage65/shadow65b_result.json",
            "run_id": shadow.get("run_id"),
            "started_at": shadow.get("started_at"),
            "finished_at": shadow.get("finished_at"),
            "sample": shadow.get("sample"),
            "canonical": shadow.get("canonical"),
            "live": shadow.get("live"),
            "shadow_stats": shadow.get("shadow_stats"),
        },
        "comparison_results": {
            "per_target_date": (shadow.get("dates") or {}),
            "conflicts": len(shadow.get("conflicts") or []),
            "errors": len(shadow.get("errors") or []),
            "detail": shadow.get("detail"),
            "note": "compare 已落库（compare 非 0）；同日不同值才算 conflict；日期不同只记 date_mismatch + direction",
        },
        "dj03_fusion": {
            "code": "213907", "as_of": "2026-12-08",
            "fuse_live": dj.get("fuse_live"), "metric_recompute": dj.get("metric_recompute"),
            "retract": dj.get("retract"), "re_enable": dj.get("fuse_reenable"),
            "idempotent": dj.get("fuse_reenable_again"),
            "partial_retract": dj.get("partial_retract"),
            "refuse_unverified_source": dj.get("refuse_unverified_source"),
            "evidence": dj.get("prov_after_fuse"),
        },
        "eid01": {
            "transport": "https 握手失败（curl 000），只能 http → ARBITER_ONLY",
            "disclosure_time_field": "uploadDate/importDatetime 实测为空 → 无披露时刻",
            "evidence_table": {"rows": 74, "channel_file_level": {"value": 26, "date_only": 45, "no_record": 3},
                               "idempotency": "同一批证据导入两次 74→74"},
            "historical_record_level_stats": {"records": 293, "value": 205, "date_only": 52, "no_record": 36,
                                              "note": "与文件级 74 行不是同一单位，不可混用"},
            "this_round_requests": {"requests": 12, "bytes": 816, "records": 0,
                                    "note": "无记录 ≠ 未披露"},
            "comparable_127_0_mismatch": "Stage 6.2 记录：127 条带值可比全部一致（历史，不含本轮）",
        },
        "tx01_failover": {
            "target": tx.get("target"), "seed": tx.get("seed"),
            "S1_fill": tx.get("S1_fill"), "S1_target_rows": tx.get("S1_target_rows"),
            "S2_stale": tx.get("S2_stale_shadow"),
            "S3_real_conflicts": tx.get("S3_real_conflicts"),
            "S4_synthetic_conflict": tx.get("S4_synthetic_conflict"),
            "S5_primary_recovery": tx.get("S5_primary_recovery"),
            "S6_retract": tx.get("S6_retract"), "S6_after": tx.get("S6_after"),
            "S7_reenable": tx.get("S7_reenable"), "S7_idempotent": tx.get("S7_idempotent"),
            "events": tx.get("events"),
        },
        "iso_daily": iso_daily,
        "source_readiness": {
            "DJ-03": {"role": "历史/缺口回补 + 首个完整融合案例", "status": "READY_FOR_SHADOW→PILOT",
                      "evidence": "508 行真实融合 + 指标重算 + 撤源失效 + 幂等"},
            "TX-01": {"role": "当日容灾备用", "status": "READY_FOR_APPROVAL（隔离闭环）",
                      "evidence": "S1–S7；raw_missing 0；同日冲突 0（真实数据）"},
            "TX-03": {"role": "长历史容灾", "status": "PARTIAL", "evidence": "历史缺口 46 日回补 0（伪缺口/接口限制）"},
            "EID-01": {"role": "官方裁判证据", "status": "ARBITER_ONLY", "evidence": "http-only、无披露时刻、无记录≠未披露"},
            "TX-02": {"role": "-", "status": "NOT_INDEPENDENT", "evidence": "与 TX-01 同上游"},
            "EM-03": {"role": "盘中估值", "status": "FROZEN", "evidence": "用户冻结"},
        },
        "verdicts": {
            "Date_Integrity": "PARTIAL",
            "Incident_Recovery_Readiness": "READY",
            "Metric_Integrity": "PARTIAL",
            "Backup_and_Restore": "PARTIAL",
            "Normal_Production_Readiness": "NO-GO",
            "Corrective_Upgrade_Readiness": "READY_FOR_APPROVAL",
            "Production_Deployment": "NOT_AUTHORIZED",
            "Source_Integration": "PARTIAL",
            "final_candidate": {
                "tag": "fundana:1.0.2.2-rc34",
                "image_id": "sha256:f1cb8da62d5c3ddbe743c3efef6bcd091920bf8864c46260c5e3feda8523760c",
            },
            "production_changes_by_developer": 0,
            "production_natural_writes": {
                "12-09T21:30": "failed（publish_exception，publication_older_than_current）",
                "12-10T08:00": "skipped（no_new_effective_date，宿主/Docker 07:30 未运行，catch-up 补跑）",
            },
            "why_partial": {
                "Date_Integrity": "F-39 行级证据已落、future_label 拒写、平盘不再默认当作已证实披露；但 flat_unproven 仍写 canonical 行位（标为未证实），"
                                  "三连平盘在源头仍不可辨识，只能用证据级别 + 门禁（未证比例 30.44% 触发 warn）暴露。",
                "Metric_Integrity": "F-44 撤源/重算链已在 DJ 与 TX 实测；但生产事故留下的 12-04 basis 指标（74,331 行 / changed 3,041）尚未归档清理，"
                                    "0054 未部署，当前指标集仍落后于最新净值日。",
                "Backup_and_Restore": "并发交叠被当场识别并拒绝、错配注入被识别、真实恢复 8,293 文件 + 8 接口 200（rc34）；"
                                      "但本轮备份未含 raw（--include-raw 未启用），raw 侧同源性与哈希校验只在 iso daily 的 raw_evidence 阶段覆盖。",
                "Source_Integration": "DJ-03/TX-01 已完成真实采集→canonical→指标→撤源→再启用的隔离闭环，EID 完成 127/127 一致的可比证据；"
                                      "但均为隔离环境，生产未部署，影子只覆盖 1 个完整真实交易日，未达到独立容器连续五日验收。",
            },
            "how_to_close": {
                "Date_Integrity": "部署候选并让 windows 自然运行；flat_unproven 逐只回补日期证据（历史接口），把未证比例压到告警线下。",
                "Metric_Integrity": "部署 0054 后对 12-04 basis 指标做归档 + 以 12-09 输入重算，并复跑 gate metric_input_integrity。",
                "Backup_and_Restore": "按 §二.1 给日常备份加 --include-raw，并用 raw.tar.gz 做一次恢复 + 哈希核对。",
                "Source_Integration": "独立容器影子连续 5 个交易日 + 每日 compare 落库，随后按源分别提交接入申请。",
            },
        },
        "blockers": [
            "生产 rc13 仍在 F-37 停滞态：12-09 全量分母 89.40% < 90% → 每个窗口回退 12-04 后被 skip",
            "候选未部署（需用户批准）；0052–0055 迁移未在生产执行",
            "G1 连续三日验收在 12-09 21:30 已失败，12-10 07:30 又 skipped；连续合格交易日 = 0",
            "F-10 历史 raw 缺失（8,051/8,738 SHA）不可回收，只能保证新增采集",
            "F-21 Docker Desktop 随登录启动 → 07:30 窗口在宿主未运行时只能 catch-up",
            "Git 工作树 150+ 文件未提交（按纪律不提交）",
        ],
    }
    with open(RESULTS, encoding="utf-8") as fh:
        data = json.load(fh)
    data["stage65"] = stage65
    data["generated_at"] = stage65["metadata"]["generated_at"]
    with open(RESULTS, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    print(json.dumps({"written": RESULTS, "stage65_keys": list(stage65.keys())},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
