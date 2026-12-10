import json, io, os
p = "audit/reports/current/source_test_results.json"
with io.open(p, encoding="utf-8") as f:
    d = json.load(f)
d["stage67"] = {
  "metadata": {
    "stage": "6.7",
    "generated_at": "2026-12-10T15:05:00+08:00",
    "task": "m14193 Stage 6.7 + m14399 core business goals",
    "repo_head": "f1c7db8",
    "push": "PUSHED to https://github.com/lebond2021/fundana.git",
    "note": "所有数字来自生产只读查询或真实 CLI 执行；未迁移、未改门禁"
  },
  "images": {
    "1.0.4": {"id": "sha256:702144ca3ce0d45f156daee775d4a926ae5fa27b3db5e48edd9eeee5a400dbeb",
              "revision": "c66bd2e", "host_tests": "1349/skipped 12/OK 120.3s", "image_tests": "1350/skipped 12/OK 127.1s"},
    "1.0.5": {"id": "sha256:87a1cf0492f4c5555f31d1fe99f20902f4272fc7a7c5cee3ab8ebe6efc51d877",
              "revision": "f1c7db8", "host_tests": "1353/skipped 12/OK 121.6s", "image_tests": "1353/skipped 12/OK 132.9s",
              "python_files_identical_to_worktree": 134}
  },
  "deployment": {
    "state_package": {"path": "backups/prod-pre104/20261210T140017-pre-1.0.4", "bytes": 8451263349,
                      "elapsed_min": 27, "verify_ok": True, "protected": True,
                      "raw_tar_bytes": 109261817, "reports_tar_bytes": 58750075, "state_tar_bytes": 176263471},
    "api_container": {"image": "fundana:1.0.5", "healthy": True},
    "scheduler_container": {"image": "fundana:1.0.5", "healthy": True, "next_run": "2026-12-10T21:30:00",
                            "restarted_0700_window": False},
    "endpoints_after_1_0_4": {"healthz": 200, "health_daily": 503, "funds_000003": 200, "rankings": 200,
                              "publications_current": 200, "universe_coverage": 200, "operations_status": 200,
                              "health_daily_note": "503 因 scheduler 停止，语义正确"},
    "health_daily_after_1_0_5": 200
  },
  "daily_run": {
    "run_id": "20261210T144213-daily-ea919b", "trigger": "manual", "force": False,
    "status": "skipped", "stage": "deferred_pending_disclosure",
    "reason": "coverage_below_publish_threshold",
    "candidate_nav_as_of": "2026-12-09", "candidate_covered": 7817, "universe": 8742,
    "candidate_coverage_pct": 89.42, "candidate_coverage_pct_eligible": 93.26,
    "published_nav_as_of": "2026-12-08", "generation_before": 96, "generation_after": 96,
    "context_id": "8862a19a8bf4d83b21c31739ec2495fe",
    "started_at": "2026-12-10T14:42:13+08:00", "finished_at": "2026-12-10T14:44:18+08:00"
  },
  "coverage_structure": {
    "unit": "只读生产库，按 navcadence.expected_on(schedule_class, day, cadence_weekday) 计算应披露分母",
    "rows": [
      {"date": "2026-12-03", "pool": 8754, "covered": 7820, "full_pct": 89.33, "expected": 7552, "expected_covered": 7503, "expected_pct": 99.35},
      {"date": "2026-12-04", "pool": 8754, "covered": 8312, "full_pct": 94.95, "expected": 8000, "expected_covered": 7977, "expected_pct": 99.71},
      {"date": "2026-12-07", "full_pct": 89.31, "expected_pct": 99.35},
      {"date": "2026-12-08", "full_pct": 89.49, "expected_pct": 99.42},
      {"date": "2026-12-09", "full_pct": 89.30, "expected_pct": 99.35}
    ],
    "pool_composition_1209": {"daily": 7810, "daily_covered": 7759, "weekly": 466, "irregular": 17,
                              "unknown": 70, "no_series": 391, "no_series_covered": 0},
    "conclusion": "90% 全量池门禁在非周五结构性不可达；按各自披露节奏为 99.3%-99.7%。用户 P0-1 禁止缩分母，本轮不改门禁，作为 F-56 决策项上报"
  },
  "eid_probe": {"codes": 25, "window": "2026-12-01..2026-12-09", "interval_s": 6,
                "verdict": {"value_match": 25, "mismatch": 0, "date_only": 0, "no_record": 0},
                "note": "aaData 是对象数组（valuationDate/shareNetValue/totalNetValue）；首版按列表解析得 25 个 date_only 属误判",
                "evidence": "audit/2026-12-api-audit/stage67/eid_probe67_result.json"},
  "tx_pilot": {"command": "nav-fuse --source tx_nav --from-missing --limit 40 --as-of 2026-12-09",
               "run_id": "20261210T144440-nav-fuse-d2eb56", "codes": 40, "inserted": 1,
               "skipped_existing": 39, "conflicts": 0, "pages": 40, "raw_missing": 0,
               "interpretation": "14:42 daily 已补齐 12-09（14:00 探针缺 220 只），TX 只补进 1 只：当日缺口多为披露时点问题，不是渠道缺失"},
  "dj_pilot": {"command": "nav-fuse --source dj_nav --codes 213907 --as-of 2026-12-09",
               "run_id": "20261210T144856-nav-fuse-e5376d", "codes": 1, "inserted": 509,
               "span": ["2024-11-06", "2026-12-09"], "date_evidence": "provider_dated",
               "acc_nav": None, "growth_pct": None, "conflicts": 0, "pages": 2, "raw_missing": 0,
               "metric_rows_after": 0,
               "note": "acc_nav 一律 NULL（蛋卷不提供累计净值，不编造）；指标在下一轮 daily 的 metrics 阶段生成"},
  "metric_pit_check": {"as_of": "2026-12-04", "rows_in_metric_daily": 25179,
                       "method": "抽 8 只 x 3 周期（90/365/1095）用当前代码 dry-run 重算并与库内值逐字段比对",
                       "diffs": 0, "verdict": "合法 PIT 快照，不是污染",
                       "code": "metrics/engine.py:38 load_series 带 nav_date <= as_of"},
  "defects": {
    "F-51": {"status": "FIXED", "desc": "未证实净值进入历史指标（load_series 只在 as_of 当天排除）"},
    "F-52": {"status": "FIXED", "desc": "同日修订后仍继承旧 provider_dated（证据继承 CASE 只看日期）"},
    "F-53": {"status": "FIXED", "desc": "受控融合 CLI 缺失（nav-fuse/nav-retract/select_missing）"},
    "F-54": {"status": "FIXED", "desc": "连续窗口无成功时无告警（ops_health._stall_block）"},
    "F-55": {"status": "FIXED", "desc": "Lease 缺 release() 导致 nav-fuse 后日更锁泄漏",
             "evidence": {"leaked_lock": "fence 7, released_at null at 14:44:53",
                          "rejected_run": "20261210T144505-nav-fuse-f6c2bb skipped lock_held",
                          "force_release": ["2026-12-10T14:48:44+08:00", "2026-12-10T14:49:13+08:00"],
                          "fixed_verified": "2026-12-10T14:56:24 released_at 非空 + daily_lock_event released"}},
    "F-56": {"status": "OPEN", "desc": "90% 全量池门禁结构性不可达（仅周五可过）", "needs": "用户决策 D-56"}
  },
  "natural_windows": {"attempted": 3, "passed": 1, "failed": 1, "missed": 1,
                      "consecutive_qualified_trading_days": 0,
                      "windows": [
                        {"slot": "2026-12-09T07:30", "result": "success", "image": "1.0.2-rc13"},
                        {"slot": "2026-12-09T21:30", "result": "failed", "reason": "F-37 effective date rollback"},
                        {"slot": "2026-12-10T07:30", "result": "missed_then_catchup_skipped", "reason": "host down (F-21)"},
                        {"slot": "2026-12-10T21:30", "result": "PENDING"},
                        {"slot": "2026-12-11T07:30", "result": "PENDING"},
                        {"slot": "2026-12-11T21:30", "result": "PENDING"}]},
  "regression": {"host": {"collected": 1353, "skipped": 12, "ok": 1353, "elapsed_s": 121.6},
                 "image_1_0_5": {"collected": 1353, "skipped": 12, "ok": 1353, "elapsed_s": 132.9},
                 "new_tests": {"file": "tests/test_stage67.py", "count": 17}},
  "judgments": {
    "git": "COMMITTED/PUSHED",
    "production": "DEPLOYED (1.0.5)",
    "date_integrity": "PARTIAL",
    "metric_integrity": "PARTIAL",
    "backup_restore": "PASS",
    "source_pilot": "PARTIAL",
    "resource_governance": "PASS",
    "natural_window": "0/3"
  }
}
with io.open(p, "w", encoding="utf-8") as f:
    json.dump(d, f, ensure_ascii=False, indent=2)
print("keys:", list(d.keys()))
print("size:", os.path.getsize(p))
