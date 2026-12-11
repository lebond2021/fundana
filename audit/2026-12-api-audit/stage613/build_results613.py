
import json, pathlib, datetime
ROOT = pathlib.Path("C:/Users/nick/Documents/fund/fund")
p = ROOT / "audit/reports/current/source_test_results.json"
d = json.loads(p.read_text(encoding="utf-8"))
facts = json.loads((ROOT / "audit/ui/stage613/_tools/deployed_facts_1022.json").read_text(encoding="utf-8"))
env = facts["env"]

# ---- 修正 stage612 公告段：保留原样，标注被取代与根因 ----
old = d["stage612"]["corporate_actions_announcement"]
d["stage612"]["corporate_actions_announcement"] = {
    "status": "SUPERSEDED_BY_STAGE613",
    "superseded_at": "2026-12-11T17:20:00+08:00",
    "superseded_by": "stage613.corporate_actions_announcement",
    "root_cause": "该段由补丁脚本按基金代码清单生成，只写入 fcode/name，status/amount/ex_date 等字段全部留 null，从未读取当时的分红证据文件；报告正文却按'10 只公告金额匹配'叙述。",
    "as_written": {k: old[k] for k in ("evidence", "announcement_level_count", "missing_count")},
    "as_written_items_count": len(old.get("items") or []),
}

stage = {
  "metadata": {
    "stage": "6.13",
    "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    "task_book": "C:/Users/nick/Downloads/Fundana_Stage_6.13_Codex_Prompt.md",
    "git_sha": "0e9fdca",
    "git_sha_full": "0e9fdcae8f0b488d75edec447abdbe944fd43b47",
    "image": "fundana:1.0.22",
    "image_id": "sha256:2404fe1284f23fcd0afca1fcd821b4e9da4fb709447aa2e1b9f5b14beec4e0e5",
    "schema": "0064_coverage_evidence_and_guard.sql",
    "migrations": 64,
    "tables": 82,
    "generation": 100,
    "publication_id": "19d13f5a71a5469fa7a93078370b418a",
    "nav_as_of": "2026-12-10",
    "metric_as_of": "2026-12-10",
    "contracts": {"risk": "fundana-risk-2026.12.1", "coverage_evidence": "coverage-evidence-2026.12.2", "coverage_policy": "coverage-policy-2026.12.1"},
    "deployed_at": "2026-12-11T16:51+08:00",
    "note": "1.0.21 → 1.0.22 仅版本声明变化，schema/generation/publication 均未变"
  },
  "version_single_source": {
    "defect": "F-87",
    "before": {"image": "fundana:1.0.21", "app_yaml_code_version": "0.1.0", "fundana___version__": "0.1.0", "dockerfile_BUILD_VERSION": "0.1.0", "healthz_code_version": "0.1.0"},
    "after": {"image": "fundana:1.0.22", "app_yaml_code_version": "1.0.22", "fundana___version__": "1.0.22", "dockerfile_BUILD_VERSION": "1.0.22", "healthz_code_version": env["healthz"]["code_version"]},
    "guard_test": "tests/test_release_version.py（6 例：semver、app.yaml、Dockerfile ARG、README 徽章、CHANGELOG 顶部、禁止残留 0.1.0）",
    "production_evidence": "/api/v1/healthz → {status ok, tables 82, code_version 1.0.22}"
  },
  "datasets": env["datasets"],
  "coverage": {
    "mode": "active_pilot",
    "target_date": "2026-12-10",
    "due_universe_size": 7932, "verified_due_covered": 7720, "due_pct": round(7720/7932*100, 2), "due_threshold": 97.0,
    "full_universe_size": 8742, "legacy_coverage_pct": 88.88, "full_threshold": 88.0,
    "qualified": True, "unknown_or_unverified_due": 212, "unknown_schedule_count": 83,
    "by_class": {
      "daily": {"n": 7818, "due": 7818, "due_covered": 7698, "nav_on_date": 7711, "unknown_or_unverified": 120},
      "irregular": {"n": 26, "due": 26, "due_covered": 19, "nav_on_date": 19, "unknown_or_unverified": 7},
      "unknown_schedule": {"n": 83, "due": 83, "due_covered": 3, "nav_on_date": 3, "no_series": 49, "unknown_or_unverified": 80},
      "weekly": {"n": 455, "due": 5, "due_carryover": 5, "due_covered": 0, "not_due": 450, "nav_on_date": 21},
      "lifecycle_pending": {"n": 360, "due": 0, "not_due": 360, "no_series": 305, "nav_on_date": 16}
    },
    "denominator_sums_ok": True,
    "evidence_status": "unverified（gen100 上下文建于 0064 之前，无冻结 coverage_evidence；publication_assessment 表为空）",
    "old_reading": {"value_pct": 92.20, "verdict": "不可复现，作废", "reason": "该读数来自 6.11 的旧驱动口径，用当前 pools 的任何分区都复现不出对应分母（最接近 7720/8373=92.20% 而 8373 不对应任何现有集合），不得再引用"}
  },
  "forward": {
    "total_rows": 201192, "distinct_funds": 2875,
    "matured": 22903, "matured_horizon": "仅 30 天",
    "not_ready": {"30d": 27395, "90d": 50298, "180d": 50298, "365d": 50298},
    "revision": "forward_observation 无逐行历史版本，状态原地更新（computed_at 覆盖），24,581 是修复 due_only 刷新前的读数",
    "residual": "90/180/365 天观察全部 not_ready，成熟度只覆盖 30 天口径"
  },
  "lifecycle": {
    "distribution": [
      {"lifecycle_state": "ACTIVE", "disclosure_state": "NOT_DUE", "availability_state": "AVAILABLE", "n": 7972},
      {"lifecycle_state": "TERMINATED", "disclosure_state": "NOT_DUE", "availability_state": "AVAILABLE", "n": 494},
      {"lifecycle_state": "UNKNOWN", "disclosure_state": "UNKNOWN", "availability_state": "AVAILABLE", "n": 372},
      {"lifecycle_state": "UNKNOWN", "disclosure_state": "UNKNOWN", "availability_state": "NOT_CHECKED", "n": 314},
      {"lifecycle_state": "UNKNOWN", "disclosure_state": "UNKNOWN", "availability_state": "NO_VENDOR_NAV_SERIES", "n": 40},
      {"lifecycle_state": "ACTIVE", "disclosure_state": "DUE", "availability_state": "AVAILABLE", "n": 20},
      {"lifecycle_state": "ACTIVE", "disclosure_state": "UNKNOWN", "availability_state": "AVAILABLE", "n": 3}
    ],
    "no_nav_series": 354,
    "cliff_2027_01_07": {"affected": 224, "note": "224 只 not_before=2027-01-07，届时若仍无净值将使到期分母升至 8,156，97% 门槛需要 7,912 只覆盖（当前 7,720）"}
  },
  "holdings": {
    "period": "2026Q3", "rows": 110490, "funds": 7897,
    "prev_period": {"period": "2026Q2", "rows": 85545},
    "stage612_before_fix": {"rows": 147513},
    "non_positive_pct_nav": 2265,
    "pct_nav_gt100": {"n": 5, "max": 125.54, "samples": ["008659 22国开05 105.24", "010502 18国开05 105.19", "016314 26国债15 125.54", "016315 26国债15 125.54", "020351 26超长特别国债02 102.20"]},
    "row_vs_exclusion": "147,513 → 110,490 的差额来自两批重采（1,207 + 1,220 只）按 td 序号错列导致的行覆盖写回，不是删除合法持仓；2,265 条 pct_nav<=0 为报告期占位行，已排除出权重统计但保留在库"
  },
  "corporate_actions_announcement": {
    "evidence": "audit/2026-12-api-audit/stage613/dividend_evidence_v2.json",
    "generated_at": "2026-12-11T15:55:58+08:00",
    "funds": 15, "records": 25, "announcement_level_records": 20,
    "pdf_cached": 49, "pdf_downloaded_new": 0, "pdf_sha256_computed": 49, "unique_pdf_sha256": 21,
    "vendor_matched": 20, "vendor_mismatched": 0, "no_event": 4, "not_participating": 1, "skipped_class_dash": 7,
    "unit_policy": {"announcement_basis": "元/10 份", "formula": "per_share = per_10 / 10", "forbidden": "不得二次除 10"},
    "self_check": {"per_share_recalc_all_ok": True, "samples": "290009 0.225→0.0225, 110027 1.78→0.178"},
    "db_table": {"dividend_VENDOR_CONSISTENT": 506, "dividend_DERIVED_SERIES": 163, "dividend_CONFLICT": 2, "split_DERIVED_SERIES": 29, "split_VENDOR_DECLARED": 1, "source": "em_pzd"}
  },
  "boards_gen100": {"bond_watch": 106, "bond_core": 43, "bond_stable": 33, "bond_rookie": 30, "bond_long": 20, "bond_locked": 14, "bond_enhanced": 11, "bond_core10": 10},
  "l8r": {"layer_reached_L8R": 11, "note": "gen100 冻结值；6.11 的 9 解除/2 仍拦/7 新增是 shadow 重算结果，集合不同"},
  "metric_end_date": {"2026-12-10": 54299, "2026-12-04": 3374, "2026-12-09": 518, "2026-12-08": 182, "2026-12-07": 56},
  "nav_rows_by_date": {"2026-12-07": 7819, "2026-12-08": 7835, "2026-12-09": 7821, "2026-12-10": 7770},
  "buyable": {"2026-12-11": {"confirmed_yes": 6209, "confirmed_no": 2190, "unknown": 355}},
  "guards": {
    "commands_with_guard": ["repair-metrics", "rebuild-metrics", "holdings-repair", "corporate-actions-backfill", "family-repair", "canonical-write", "retract-source", "publication-repair", "migrate --apply", "backup --restore"],
    "recovery_point_ledger": {"rows": 2, "schema_version_null": True, "generation_null": True, "detail": "20261211T134800-pre-1.0.19 protected=1 includes_raw=1；20261211T153326-stage613-drill protected=0 includes_raw=1"},
    "honest_gap": "台账字段仍为 NULL；manifest 已能读 db 子对象，但写入台账时没有回填，属未闭环项（F-88）"
  },
  "backups": {
    "packages": 8, "bytes": 70000915922, "du": "66G",
    "list": ["20261210T080503-daily", "20261210T182952-pre-1.0.8", "20261210T220640-pre-1.0.11", "20261211T074346-daily", "20261211T134800-pre-1.0.19", "20261211T1535-stage613-drill", "pre1016-holdings", "prod-pre106"],
    "deleted_in_stage612": ["prod-pre102", "prod-pre103", "prod-pre104"],
    "deleted_disclosure": "prod-pre102 曾标注 PROTECTED 且含 raw，已随 Stage 6.12 清理删除，不可恢复；当时台账尚未建立，删除未留 recovery_point 记录。Stage 6.12 报告'PROTECTED 全保留'属不实陈述，本轮如实登记，不做补救性改写。",
    "current_recovery_capability": "20261211T134800-pre-1.0.19（schema 0064/gen100，protected，含 raw）+ 当日恢复演练通过"
  },
  "restore_drill": {
    "package": "20261211T153326-stage613-drill", "schema": "0064", "generation": 100,
    "restore_s": 1124.6, "db_copy_s": 960.5, "report_files": 9311, "raw_files": 3929, "raw_bytes": 134109147,
    "startable": True, "problems": [], "restart_to_healthy_ms": 4724,
    "semantic_checks": 6, "verify_db_ok": True
  },
  "ui": {
    "zip": "audit/ui/stage613/ui_screenshots_stage613.zip", "bytes": 2385949, "entries": 29, "shots": 24,
    "routes_covered": 16, "metadata": ["README.md", "screenshot_index.json", "route_inventory.json", "feature_entry_matrix.json", "user_journeys.json"],
    "captured_on": {"git_sha": "0e9fdca", "image_id": "sha256:2404fe1284f23fcd0afca1fcd821b4e9da4fb709447aa2e1b9f5b14beec4e0e5", "app_version": "1.0.22", "publication": "19d13f5a71a5469fa7a93078370b418a", "generation": 100, "data_as_of": "2026-12-10"},
    "stage612_defect": "旧包 89 项中 79 张 feature_ids 为空、归档路径 0/89 直接匹配、deployed 只 10 张 —— 已在 stage613 重建为 24 张 + 16 路由全量覆盖 + 元数据齐全"
  },
  "tests": {"host": {"collected": 1600, "skipped": 12, "ok": True, "elapsed_s": 182.8}, "image": {"collected": 1600, "skipped": 12, "ok": True, "elapsed_s": 193.847}},
  "github": {
    "tag": "v1.0.22", "tag_object": "6a73a72c0444d1c8e967143435df76bf84f01de9", "target": "0e9fdcae8f0b488d75edec447abdbe944fd43b47",
    "release": "https://github.com/lebond2021/fundana/releases/tag/v1.0.22",
    "prerelease": True, "assets": 0,
    "reason_prerelease": "自然验收 0/3，按 §11 不得冒充稳定/latest",
    "actions": "NOT_USED（.github/workflows 为空）"
  },
  "resource_close": {
    "docker_images_total": 38, "docker_images_size_gb": 10.44, "fundana_tags": ["1.0.22", "1.0.21"],
    "containers": {"total": 10, "running": 6, "fundana": 2},
    "volumes": {"total": 64, "active": 5, "fundana": ["fundana-var", "fundana-reports"]},
    "build_cache_gb": 28, "host_free_gb": 429, "host_total_gb": 953, "host_used_pct": 56,
    "backups_gb": 66, "audit_stage613_mb": 11
  },
  "contradictions": [
    {"id": 1, "claim": "Stage6.12 10 只公告金额匹配", "source": "stage612.corporate_actions_announcement 写 announcement_level_count=0 / missing 15 / 字段全 null", "verdict": "CONTRADICTION_CONFIRMED", "resolution": "根因为生成器只写代码与名称；已用 dividend_evidence_v2.json 重建（20 条公告级、pdf_sha256 21 个、单位 per_10/10），stage612 段标注 SUPERSEDED 并保留原样"},
    {"id": 2, "claim": "F-78 旧读数 92.20% 与同日 pilot 97.33%；四种状态却列五种", "source": "pools_json.by_class 与 coverage_evidence 代码常量", "verdict": "PARTIAL_CONFIRMED", "resolution": "92.20% 分母 8,373 不对应现有任何集合，作废；97.33% 可复现（7,720/7,932）。状态常量实际五种（qualified/unqualified/incomplete/inconsistent/unbound），报告写四种为错，已改"},
    {"id": 3, "claim": "7,720/7,932 与排除 221 导致 100.12%", "source": "pools 分区", "verdict": "CONFIRMED_MATH_ERROR", "resolution": "97.33% 成立；100.12% 是分母被错误缩小的情景，不可用于任何结论。集合口径：354=无净值序列、314=未核查、224=2027-01-07 悬崖、221=其中已到期未出净值交集"},
    {"id": 4, "claim": "概览指标 12-04 / 榜单 12-10 / JSON metric_as_of 12-10", "source": "api/server.py _overview 旧 effective_date", "verdict": "BUG_FIXED", "resolution": "概览改用 publication.metric_as_of，1.0.21 起状态栏与 datasets 均 12-10；旧 12-04 来自 90% 旧路径 effective_date=12-04"},
    {"id": 5, "claim": "三段历史 EW 是真实冻结策略前瞻", "source": "shadow_cohort / 曲线点", "verdict": "FALSE_FRAMING_CORRECTED", "resolution": "三段为事后重建的等权曲线，非冻结策略；W1 为正（+0.5894%），54 个曲线点为日频重算，不得断言三段均负或策略未跑赢"},
    {"id": 6, "claim": "前瞻计数器 24,581", "source": "forward_observation", "verdict": "STALE_READING", "resolution": "当前 matured=22,903（仅 30d）；24,581 是 due_only 修复前读数；表无逐行版本，状态原地更新"},
    {"id": 7, "claim": "Q3 147,513/110,490/108,225 与 37,023 消失", "source": "fund_holding_bond", "verdict": "CONFIRMED_WITH_EXPLANATION", "resolution": "重采覆盖写回使行数下降，非删合法持仓；110,490 行/7,897 只；2,265 条 pct_nav<=0 为占位行保留在库但排除出权重统计；108,225 为再扣非正权重后的口径"},
    {"id": 8, "claim": "326 分类抽样 8 个冲突即合同级分类冲突", "source": "fund_style / fund_profile", "verdict": "OVERSTATED", "resolution": "8 个冲突基于持仓名称/波动代理，非合同级；472007 的类型与风格冲突已复核为代理误判，contract_level 结论仍缺证据"},
    {"id": 9, "claim": "L8R 9 解除/2 仍拦/7 新增即生产变化", "source": "screen_decision layer L8R", "verdict": "WRONG_SCOPE", "resolution": "gen100 生产冻结 L8R=11；9/2/7 是 shadow 重算，集合不同，不能相加或对照"},
    {"id": 10, "claim": "PROTECTED 备份全部保留", "source": "backups/ 与 recovery_point 台账", "verdict": "FALSE_STATEMENT", "resolution": "Stage 6.12 删除 prod-pre102/103/104，其中 pre102 曾为 PROTECTED 且含 raw，不可恢复；已在报告中如实登记"},
    {"id": 11, "claim": "resource_cleanup baseline 与 after 同值但 delta 非 0", "source": "stage612.resource_cleanup", "verdict": "INSTRUMENTATION_DEFECT", "resolution": "baseline 实际是收尾快照，delta 无意义；本轮无开工基线，登记为未测，下一轮开工先记录"},
    {"id": 12, "claim": "manifest_facts 已读 db 子对象、0064 完整恢复已完成", "source": "recovery_point 表", "verdict": "PARTIAL_TRUE", "resolution": "恢复演练已完成（restore_s 1124.6、6 项语义核对）；但台账 schema_version/generation 仍 NULL，未回填"},
    {"id": 13, "claim": "89 张截图覆盖最终版本且 feature_ids 完整", "source": "stage612 zip", "verdict": "FALSE", "resolution": "79 张 feature_ids 为空、归档路径 0/89 匹配、deployed 仅 10 张；stage613 重建 24 张 + 16 路由 + 5 份元数据"},
    {"id": 14, "claim": "27 功能有入口即可用", "source": "UI 功能矩阵", "verdict": "OVERSTATED", "resolution": "入口可达 ≠ 可用：本轮实测 working 19 / research_only 4 / 操作未覆盖 3 / partial 1；CSV 导出与报告下载为浏览器端生成，不保证服务端写入"},
    {"id": 15, "claim": "1.0.19 已推送即 tag/release 已存在", "source": "git ls-remote --tags / gh release list", "verdict": "CONFIRMED_MISSING", "resolution": "原先零 tag 零 release；本轮创建 annotated tag v1.0.22（指向 0e9fdca）与 prerelease，README/CHANGELOG 已核对"},
    {"id": 16, "claim": "测试与缺陷数量", "source": "unittest 输出与矩阵", "verdict": "RECOUNTED", "resolution": "宿主/镜像均 1,600 tests（skipped 12），矩阵计数按结构汇总，报告仅记录生产镜像 1.0.22 与其后纯文档提交"},
    {"id": 17, "claim": "报告头部 stage/时间/环境与自然窗口", "source": "audit_report 头与 run 表", "verdict": "UPDATED", "resolution": "头部改为 stage613/1.0.22/2026-12-11 17:20；自然窗口自 1.0.22 16:51 起算 0/3；历史失败段落保留不改"}
  ],
  "verdicts33": [
    ("Return Reconstruction", "PASS", "365 天口径 8,304 daily_growth + 47 accum_proxy + 1 price_proxy，代理不进评分"),
    ("Risk Metric Accuracy", "PASS", "150 只样本 annual/vol/mdd 零漂移；sortino 已按 mar_per 重算并对称截断"),
    ("Risk Score Scientific Validity", "RESEARCH_ONLY", "cap 命中 21.4%，bond_short 63.3% 成员 sortino 为常数，排序区分度不足"),
    ("Fundamental Risk Coverage", "PARTIAL", "持仓覆盖 7,897 只，但 5 条 pct_nav>100、2,265 条占位权重仍需清洗"),
    ("Fund Classification", "INSUFFICIENT", "合同级分类证据仍缺，8 处冲突为代理推断"),
    ("Share-class Integrity", "PASS", "同一基金多份额已按 family 折叠，5,313 家族 / 9,215 成员"),
    ("Holding Cost Accuracy", "PARTIAL", "赎回费六档可判 81.5%，1,583 只无天数档位仍 unknown"),
    ("Board Scientific Validity", "PARTIAL", "八榜 267 条，core10 ⊄ core 仍有 1 只，配额耦合已记录"),
    ("Decision-chain Reproducibility", "PASS", "screen_decision 逐层可回放，阈值证据落库"),
    ("Strategy Predictive Evidence", "INSUFFICIENT", "IC −0.0190，CI 跨 0，DSR null，n_trials 14"),
    ("Forward Observation Integrity", "PASS", "22,903 成熟观察全部有后续净值；无逐行历史为设计限制"),
    ("Coverage Policy", "ACTIVE_PILOT", "到期 97.33% / 全量 88.88%，qualified=true，gen100 证据 unverified"),
    ("PIT Integrity", "PARTIAL", "publishing 冻结 as_of，但 3,374 行指标仍 end_date=12-04"),
    ("Source Automation", "PARTIAL", "DJ dry-run 可补历史空洞，TX 关闭，EID 仅复核"),
    ("Production Safety", "PARTIAL", "守卫覆盖 10 类写入，但台账字段 NULL、非迁移写入仍靠人工纪律"),
    ("Natural Acceptance", "PENDING", "1.0.22 自 16:51 起算 0/3"),
    ("Production Deployment", "DEPLOYED", "1.0.22 双容器 healthy，healthz 1.0.22"),
    ("Git", "COMMITTED_PUSHED", "HEAD 0e9fdca 与远端 main 一致"),
    ("Resource Governance", "PASS", "镜像 38/10.44GB，fundana 2 标签，卷 64（本项目 2），宿主 429G 可用"),
    ("Corporate Action Evidence", "PARTIAL", "20 条公告级 + 21 个 PDF sha，但库内 2 条 CONFLICT 未闭环"),
    ("Holdings Data Integrity", "PARTIAL", "错列已修，残留 5 条 >100% 与 2,265 条占位"),
    ("L8R Risk Gate Validity", "PASS", "gen100 冻结 11 只，shadow 结果不混用"),
    ("Actual Forward Research Results", "INSUFFICIENT", "30 天口径组合 −0.09%，随机分位 0.07–0.12"),
    ("Same-day Publication Idempotency", "PARTIAL", "gen98/99/100 同日三次发布，签名去重有效但日期证据未冻结"),
    ("Publication Date & Coverage Integrity", "PARTIAL", "dates 一致、覆盖证据 unverified"),
    ("UI/UX Consistency", "PASS", "16 路由一致，状态栏四项与 API 一致"),
    ("User-facing Feature Entry Coverage", "PARTIAL", "19 working / 4 research_only / 3 未测 / 1 partial"),
    ("User Journey & Responsive Integrity", "PASS", "6 条旅程通过，移动端无横向溢出"),
    ("UI Screenshot Evidence", "PASS", "24 张 + 5 份元数据，16 路由全覆蓋"),
    ("Resource Cleanup & Backup Retention", "PARTIAL", "删除 3 个旧标签、清理 profile；备份 8 包含 66G，历史 PROTECTED 已丢失"),
    ("Git Commit Hygiene", "PASS", "Conventional Commits，type(scope): imperative"),
    ("Version/Tag/GitHub Release Consistency", "PASS", "tag v1.0.22 → 0e9fdca，release prerelease，镜像 revision 一致"),
    ("README & CHANGELOG Accuracy", "PASS", "九节结构、版本徽章、CHANGELOG 三档一致"),
  ]
}
stage["verdict_summary"] = {}
for name, verdict, note in stage["verdicts33"]:
    stage["verdict_summary"][verdict] = stage["verdict_summary"].get(verdict, 0) + 1
stage["verdicts33"] = [{"id": i+1, "item": n, "verdict": v, "note": note} for i, (n, v, note) in enumerate(stage["verdicts33"])]
d["stage613"] = stage
d["current"] = {
    "stage": "stage613",
    "updated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    "production": {
        "image": "fundana:1.0.22",
        "image_id": "sha256:2404fe1284f23fcd0afca1fcd821b4e9da4fb709447aa2e1b9f5b14beec4e0e5",
        "git_sha": "0e9fdca", "schema": "0064", "migrations": 64, "tables": 82,
        "generation": 100, "publication": "19d13f5a71a5469fa7a93078370b418a",
        "nav_as_of": "2026-12-10", "metric_as_of": "2026-12-10",
        "deployed_at": "2026-12-11T16:51+08:00", "containers": "api+scheduler healthy",
        "coverage_status": "unverified / coverage_evidence_missing（gen100 建于 0064 前）"
    },
    "git": {"head": "0e9fdca", "pushed": True, "tag": "v1.0.22", "release": "prerelease", "actions": "NOT_USED"},
    "natural_window": {"start": "2026-12-11T16:51+08:00", "passed": 0, "required": 3}
}
p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
print("stage613 written; verdicts:", len(stage["verdicts33"]), stage["verdict_summary"])
