#!/usr/bin/env python3
"""生成 Stage 6.1 隔离集成结果 JSON（只读 _raw_* 与本文件内已核对常量）。"""
import json
from pathlib import Path

S = Path(__file__).resolve().parent
OUT = S / "isolation_integration_result.json"

def load(name):
    t = (S / name).read_text(encoding="utf-8")
    i = t.rfind('{\n  "status"')
    if i < 0:
        i = t.find("{")
    return json.loads(t[i:])

first = json.load(open(S / "_raw_daily_first.json", encoding="utf-8"))
second = json.load(open(S / "_raw_daily_second_stages.json", encoding="utf-8"))
rollback = json.load(open(S / "_raw_rollback.json", encoding="utf-8"))
failover_daily = load("_raw_daily_failover.json")

result = {
  "image": {
    "tag": "fundana:1.0.2-rc14",
    "id": "sha256:942ee97805b24b2cd1d4784c1e0edda2053937a2d0fdeeb6d34df111fb8b697a",
    "py_identical": True,
    "py_files": 131,
    "build": {
      "command": "docker build -t fundana:1.0.2-rc14 --build-arg GIT_SHA=stage61-rc14 --build-arg BUILD_VERSION=1.0.2-rc14 --build-arg BUILD_DATE=2026-12-09T10:00:00+08:00 -f deploy/docker/Dockerfile .",
      "first_attempt": "失败：hygiene 拦截 forbidden_suffix_in_image: .hashtmp/gapdrill.db（仓库根未跟踪临时目录）",
      "remediation": "将 .hashtmp/ 移到 audit/2026-12-api-audit/stage6/_raw/hashtmp_prebuild_rc14（audit 已被 .dockerignore 排除），未改 fundana/ 与 deploy/",
      "labels": {"fundana.build.version": "1.0.2-rc14", "fundana.build.git_sha": "stage61-rc14",
                 "org.opencontainers.image.created": "2026-12-09T10:00:00+08:00"}
    }
  },
  "restore": {
    "restore_s": 731.9,
    "db_copy_s": 721.4,
    "reports_extract_s": 4.1,
    "recovery_point": {"generation": 94, "nav_as_of": "2026-12-07",
                       "schema_version": "0045_run_context_screen_link.sql",
                       "reports_generation": 94, "reports_consistent": True},
    "report_files": 7860,
    "startable": True,
    "schema_after": "0045_run_context_screen_link.sql",
    "source": "backups/prod-pre102/20261208T205752-pre-1.0.2",
    "note": "restore 内置 verify 对 7.5GB db 做 sha256 + PRAGMA quick_check，耗时约 12 分钟属正常"
  },
  "migrate": {
    "applied": ["0046_run_snapshot_immutable.sql", "0047_threshold_freeze_meta.sql",
                "0048_pool_gap_enrichment.sql", "0049_raw_evidence_gap.sql",
                "0050_publication_recovery.sql", "0051_gap_schedule_state.sql"],
    "duration_s": 1.0,
    "idempotent": True,
    "second_run": {"applied": [], "output": "迁移: 无新增", "duration_s": 1.047},
    "row_counts_before": {"fund": 9215, "fund_nav_daily": 10434860, "publication": 93, "screen_run": 129},
    "row_counts_after": {"fund": 9215, "fund_nav_daily": 10434860, "publication": 93, "screen_run": 129},
    "schema_after": "0051_gap_schedule_state.sql",
    "tables": {"before": 73, "after": 75},
    "note": "迁移前计数取自备份只读副本（restore 已校验 sha），非迁移前隔离库直读；迁移后与备份完全一致"
  },
  "daily_first": {
    "status": "ok",
    "reason": None,
    "run_id": "20261209T100126-screen-e2295e",
    "as_of": "2026-12-08",
    "nav_date": "2026-12-08",
    "elapsed_s": 234.6,
    "coverage": {"universe": 8228, "included": 8088, "coverage_pct": 91.13,
                  "universe_hash": "b51d2000d1d1"},
    "pools": {"by_reason": {"included": 8088, "lifecycle_liquidated": 445, "no_nav_never": 40,
                            "stale_no_nav": 28, "unknown_lifecycle": 99, "grace_new_fund": 1,
                            "discovered_today": 514}},
    "gaps": {
      "gap_calendar": {"checked": 0, "by_state": {}, "by_class": {}},
      "nav_gap_queue": {"attempted": 0, "plan": {"eligible": 0, "quota": {}, "used": {}}, "open": 0},
      "nav_gap_discover": {"missing_on_as_of": 500, "historical_gap": 1484, "never_nav": 139,
                           "enqueued": 2096, "skipped_over_limit": True}
    },
    "validation": {"batch_id": "daily-001f66445cc13d1e", "rows": 17061, "mismatch": 0,
                   "missing": 345, "date_shift_confirmed": 0, "date_shift_suspected": 29,
                   "date_class": {"same_day": 8273, "date_shift_suspected": 29,
                                  "undetermined": 55, "missing": 345, "stale": 1},
                   "ambiguous_equal_dates": 4691},
    "batch": {"batch_id": "cross_sample-46a426ed4549db6f", "codes": 12, "written": 1408,
              "degraded": 0, "mismatch": 0, "vendors": ["danjuan"]},
    "stages": {
      "directory": {"ok": True, "rows": 30740},
      "status": {"ok": True, "rows": 30000},
      "index": {"ok": False, "rows": 6003, "chinabond_error": "name 'raw_origin' is not defined",
                "em_index": "timeout（首轮，后续 daily 走缓存成功）", "tx_index": "ok：3 指数 × 2001 行"},
      "snapshot": {"ok": True, "written": 7771, "revisions": 0, "snapshot_rows": 25580,
                   "previous_written": 7761, "buyable_written": 8314},
      "nav_backfill": {"ok": True, "status": "not_needed"},
      "gap_calendar": {"ok": True, "checked": 0},
      "nav_gap_queue": {"ok": True, "attempted": 0},
      "nav_gap_discover": {"ok": True, "enqueued": 2096},
      "cross_check": {"ok": True, "batch_id": "daily-001f66445cc13d1e", "written": 17061},
      "cross_sample": {"ok": True, "written": 1408},
      "metrics": {"ok": True, "funds": 8228, "computed": 8088, "skipped_no_nav": 140,
                  "failed": 0, "elapsed_s": 72.1},
      "comparability": {"ok": True, "rows": 8116, "comparable": 7451,
                        "flagged": {"amortized_cost": 156, "zero_risk": 12,
                                    "sparse_nav": 462, "stale_nav": 120}},
      "factors": {"ok": True, "computed": 7727, "reliable": 7533, "skipped": 1488, "elapsed_s": 45.2},
      "mrar": {"ok": True, "computed": 5790, "skipped": 3416, "elapsed_s": 13.0},
      "fuse": {"ok": True, "coverage": 9042, "conflicts": 0},
      "screen": {"ok": True, "universe": 8206, "base_pass": 3077, "formal": 105,
                 "locked": 7, "locked_l3": 431, "watch": 63, "rookie": 84,
                 "core": 38, "core10": 10, "long": 0,
                 "batch_id": "daily-2026-12-08-v11", "frozen": True},
      "publish_signature": {"ok": True, "reason": "signature_error", "changed": None, "signature": None},
      "publish_precheck": {"ok": True, "warnings": ["formal_board_empty[bond_enhanced]: 已评估 2706 只、无一入选（合法空榜；另一侧正式榜 56 只）"]},
      "publish": {"ok": True, "generation": 95,
                  "publication_id": "5680e465d1ea4f28be9e88038fe9c4bf",
                  "tracker": {"entered": 5, "held": 33, "returned": 18, "exited": 15, "superseded": []}},
      "publish_verify": {"ok": True, "pointer_kind": "symlink"},
      "maintenance": {"ok": True, "status": "not_due"},
      "raw_evidence": {"ok": True, "scanned": 500, "missing": 500,
                       "refetched": {"attempted": 20, "ok": 14, "failed": 6}},
      "forward": {"ok": True, "members": 2314},
      "shadow_rank": {"ok": True, "core10_overlap": 3, "core50_overlap": 34},
      "shadow_forward": {"ok": True, "members": 95},
      "db_optimize": {"ok": True}
    },
    "boards": {"bond_stable": 56, "bond_enhanced": 0, "bond_core": 38, "bond_core10": 10,
               "bond_long": 0, "bond_watch": 63, "bond_locked": 7, "bond_rookie": 30},
    "publication": {"generation": 95, "publication_id": "5680e465d1ea4f28be9e88038fe9c4bf",
                    "publication_count": 94,
                    "tracker": {"prev_publication_id": "48069f312c1548bea388553e2815cfc2",
                                "entered": 5, "held": 33, "returned": 18, "exited": 15}},
    "gate": {"blocks": [], "warnings": ["formal_board_empty[bond_enhanced]"],
             "note": "publish 成功，provenance_integrity 通过（tx_jj 未参与）"},
    "signature": {"reason": "signature_error", "changed": None, "signature": None,
                  "root_cause": "fundana/publish/signature.py:42 查询 screen_board_member，但恢复库与迁移后库均无该表/视图"}
  },
  "daily_second": {
    "status": "success",
    "reason": None,
    "expected": "controlled_skip / no_material_change",
    "run_id": "20261209T100327-daily-1220b8",
    "screen_run": "20261209T101020-screen-e5ee35",
    "elapsed_s": 449,
    "coverage_pct": 91.15,
    "publication_count_before": 94,
    "publication_count_after": 95,
    "generation": 96,
    "publication_id": "4e0e4ce945f640ceaec5b2232caf4c62",
    "signature_diff": {
      "available": False,
      "reason": "signature=null（signature_error），无法比较签名",
      "board_members_identical": True,
      "board_diff": {},
      "precheck_warning": "duplicate_of_current: 与 generation 95（run 20261209T100126-screen-e2295e）榜单完全相同，仅当指标/报告内容有修正才需要重发",
      "changed": None
    },
    "note": "F-30 第二层未生效：签名计算报错被吞掉，precheck 仅告警 duplicate_of_current，仍发布 generation 96；第一层 controlled_skip 也未触发",
    "stages": {
      "snapshot": {"written": 7771, "revisions": 0},
      "nav_gap_queue": {"attempted": 500, "resolved": 7, "still_missing": 443, "fetch_failed": 50,
                        "plan": {"eligible": 783, "quota": {"missing_on_as_of": 250, "historical_gap": 150, "never_nav": 100},
                                 "used": {"missing_on_as_of": 187, "historical_gap": 263, "never_nav": 50}},
                        "open": 2089},
      "metrics": {"computed": 8088, "skipped_no_nav": 140, "failed": 0, "elapsed_s": 62.9},
      "screen": {"formal": 105, "locked": 7},
      "publish_signature": {"reason": "signature_error", "changed": None, "signature": None},
      "publish_precheck": {"warnings": ["formal_board_empty[bond_enhanced]",
                                         "duplicate_of_current: 与 generation 95 榜单完全相同"]},
      "publish": {"generation": 96, "superseded": ["5680e465d1ea4f28be9e88038fe9c4bf"],
                  "tracker_prev_publication_id": "48069f312c1548bea388553e2815cfc2"}
    }
  },
  "failover": {
    "codes": rollback["codes"],
    "written": 20,
    "nav_date": "2026-12-08",
    "write": {"raw_object": 20, "source_state": 20, "duration_s": 6.0,
              "window": "2026-12-09T10:14:56+08:00 ~ 10:15:02+08:00",
              "candidates_note": "脚本按 fcode 排序扫描缺 12-08 的代码，直到凑满 20 只（扫到 159xxx/511010）；第二次运行的 stdout 因 docker 客户端被杀丢失，逐只错误明细不可得；首次试扫 100 只时腾讯返回日期均为 12-04/12-07 或更早"},
    "metrics": {"computed": 20, "failed": 0, "elapsed_s": 0.09,
                "metric_daily_rows_as_of_2026-12-08": 60,
                "engine": "fundana.metrics.engine.compute_fund"},
    "daily": {
      "status": "failed",
      "stage": "publish",
      "error": "publication_blocked: provenance_integrity",
      "run_id": "20261209T101749-daily-646271",
      "screen_run": "20261209T102245-screen-118c6b",
      "coverage_pct": 91.4,
      "publication_count_before": 95,
      "publication_count_after": 95,
      "generation_before": 96,
      "generation_after": 96,
      "signature": {"reason": "signature_error", "signature": None},
      "precheck_warning": "duplicate_of_current: 与 generation 96 榜单完全相同",
      "provenance": {"ok": False, "status": "failed", "missing_total": 0, "bad_format_total": 0,
                     "unregistered_sources": [{"table": "fund_nav_daily", "column": "nav_source",
                                                "sources": ["tx_jj"]}],
                     "note": "tx_jj 未在 config/source_registry.yaml 注册；首次写入还用错 raw_sha（parser 哈希而非 body sha），已回填为 raw_object sha 后仍被未注册来源拦下"}
    },
    "publication_delta": {"generation_before": 96, "generation_after": 96, "count_delta": 0, "blocked": True},
    "rollback": {
      "actions": [
        "关闭采集：failover 为一次性脚本，回滚阶段未再向 qt.gtimg.cn 发起请求",
        "DELETE FROM fund_nav_daily WHERE nav_source='tx_jj'（隔离库）→ 20 行",
        "对同 20 只调用 metrics.engine.compute_fund(as_of=2026-12-08)",
        "python -m fundana daily --source manual（不带 --force）→ generation 97"
      ],
      "duration_s": 235.1,
      "deleted_rows": 20,
      "restored_publication": {"generation": 97,
                               "publication_id": "48e8bf13bfa3495397df6c5dab2add30",
                               "coverage_pct": 91.4,
                               "boards": {"bond_stable": 56, "bond_enhanced": 0, "bond_core": 38,
                                          "bond_core10": 10, "bond_long": 0, "bond_watch": 64,
                                          "bond_locked": 7, "bond_rookie": 30}},
      "residual_evidence": {"tx_jj_rows": 0, "raw_object": 20, "source_state": 20,
                            "raw_dir_files": 20,
                            "em_pzd_backfilled_same_codes": 20,
                            "note": "回滚 daily 的缺口队列用 em_pzd 回填了同 20 只 12-08 净值（resolved 100），因此覆盖率仍 91.4、bond_watch 63→64（新增 159816），未回到第 5 步的 91.15/63"}
    }
  },
  "regression": {
    "cmd": "PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q tests/test_daily_no_force.py tests/test_publish_signature.py tests/test_publish_guard.py tests/test_gap_queue.py tests/test_ops_health.py",
    "result": "80 passed in 49.09s",
    "note": "为运行 pytest 在 .venv 安装 pytest 9.2.0（原 venv 无 pytest）"
  },
  "limits": [
    "首次 docker build 被 hygiene 拦下（.hashtmp/gapdrill.db），把该未跟踪临时目录移出仓库根后重建成功；未修改 fundana/ 与 deploy/ 任何生产代码",
    "迁移前行数取自备份只读副本而非迁移前隔离库直读（restore 已对备份做 sha256 校验，二者等价）",
    "daily index 阶段 chinabond 报 name 'raw_origin' is not defined；em_index 首轮 timeout；均未修，按原样记录",
    "screen_board_member 在恢复库/迁移后库均不存在，publish_signature 恒为 signature_error，F-30 第二层未生效；同日重跑实际发布 generation 96（预期 controlled_skip）",
    "failover 首次写入 tx_jj 时 raw_sha256 用了 parser 哈希而非 raw body sha，provenance 首次拦截；回填 raw_object sha 后仍因 tx_jj 未注册于 source_registry.yaml 被拦（unregistered_sources），未改配置绕过",
    "failover daily 因 provenance_integrity 在 publish 阶段失败，publication 未增加；这是真实门禁行为，不是脚本崩溃",
    "回滚后缺口队列用 em_pzd 回填同 20 只 12-08 净值，覆盖率仍 91.4、bond_watch 63→64，无法与第 5 步状态完全一致；tx_jj 行已清零，raw/source_state 各保留 20 条",
    "同日第二次 daily 的 signature_diff 不可得（signature=null），以 precheck duplicate_of_current + 榜单集合完全相同作为替代证据",
    "四次 daily 的缺口队列消耗不同（0 / 500 / 267 / 100），会影响覆盖率与榜单的前后对比",
    "未启动 API 服务，未验证 API 层；未验证 scheduler；生产容器与生产卷全程只读",
    "清理前 docker system df：Images 16/5.471GB，Containers 5/65.54kB，Local Volumes 14/49.94GB，Build Cache 339/24.67GB；清理后 Local Volumes 12/41.48GB，镜像 fundana:1.0.2-rc14 保留"
  ]
}

OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("wrote", OUT, len(OUT.read_text(encoding="utf-8")))
