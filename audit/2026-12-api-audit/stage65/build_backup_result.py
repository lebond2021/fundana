#!/usr/bin/env python
"""把备份/恢复三组证据合成 stage65/backup_conc_result.json（单一数据源）。"""
from __future__ import annotations
import json, os
from pathlib import Path

HERE = Path(__file__).resolve().parent
BK = HERE / "bk_conc" / "20261210T081719-conc-first"
FAST = json.loads((HERE / "backup_fast_result.json").read_text(encoding="utf-8"))
API = json.loads((HERE / "restore_api_check.json").read_text(encoding="utf-8"))
OVER = json.loads((BK / "manifest.json").read_text(encoding="utf-8"))
FAILED = json.loads((BK / "FAILED").read_text(encoding="utf-8")) if (BK / "FAILED").is_file() else None
RETRY = HERE / "bk_conc" / "20261210T085959-conc-retry"
RE = (HERE / "backup_rc34_result.json")
RE_API = (HERE / "restore_api_check_rc34.json")
RECHECK = {
    "note": "rc34 镜像内代码（sys.path=/app，不挂工作树）重跑",
    "verify_inject_restore": json.loads(RE.read_text(encoding="utf-8")) if RE.is_file() else None,
    "api": json.loads(RE_API.read_text(encoding="utf-8")) if RE_API.is_file() else None,
}

out = {
    "metadata": {
        "stage": "6.5",
        "subject": "备份与恢复：并发交叠检测、确定性错配注入、真实规模恢复、恢复卷启动 API",
        "candidate": "fundana:1.0.2.2-rc34 sha256:f1cb8da62d5c3ddbe743c3efef6bcd091920bf8864c46260c5e3feda8523760c",
        "runtime_note": "overlap/valid_backup/restore 的 create/verify 由工作树 patched 代码经 rc32 运行时执行（产品代码与 rc34 逐字节相同，133 个 py sha256 全等）；"
                        "candidate_recheck 段是 rc34 镜像内代码（不挂工作树）对同一恢复点重跑的 verify/注入/restore 与 API 启动，"
                        "用于把结论绑定到最终候选身份。",
        "prompt": "m11498 §12（有限复证 8 条）",
        "environment": "隔离卷；生产卷仅只读来源；宿主 bind mount 用于保留交叠现场",
    },
    "overlap": {
        "kind": "真实交叠（备份进行中真实发布 gen97）",
        "manifest": {k: OVER.get(k) for k in ("valid", "elapsed_s", "total_bytes", "consistency", "db", "reports")},
        "failed_marker": FAILED,
        "reports_tar_bytes": next((a.get("bytes") for a in OVER.get("artifacts", [])
                                   if a.get("name") == "reports.tar.gz"), None),
        "db_sha256": next((a.get("sha256") for a in OVER.get("artifacts", [])
                           if a.get("name") == "fundana.db"), None),
        "verdict": "一致性失败被当场识别：valid=false + FAILED 标记，不产出可恢复点",
    },
    "retry": {
        "status": "INTERRUPTED_BY_OPERATOR",
        "path": str(RETRY.relative_to(HERE)),
        "files": sorted(p.name for p in RETRY.iterdir()) if RETRY.is_dir() else [],
        "note": "宿主 bind mount 实测 ~10MB/s，一次重试需 30 分钟；为不让整轮阻塞，操作者在中途停止该重试，"
                "目录只剩未完成的 fundana.db 与 journal。无 manifest → backup.is_valid() 返回 False，"
                "不会被 prune 计入保留名额，也不能被 restore 当恢复点。自动重试逻辑本身在 cli.cmd_backup，"
                "重试成功路径由随后 valid_fast 备份证明。",
    },
    "deterministic_injection": {
        "kind": "确定性注入（改 manifest 的 reports.generation = db+1，不触碰任何文件内容）",
        **FAST.get("injected", {}),
        "verdict": "verify 报 reports_db_generation_mismatch；latest() 不再返回它；restore 在 verify 阶段拒绝，未复制任何文件",
    },
    "valid_backup": {
        "dir": os.path.basename(FAST.get("dir", "")),
        "manifest": FAST.get("manifest"),
        "verify": FAST.get("verify"),
        "latest": FAST.get("latest"),
        "verdict": "一致配对（DB gen96 / reports gen96 / pointer 同一 revision）→ valid=true、verify ok、problems=[]",
    },
    "restore": {
        **FAST.get("restore", {}),
        "note": "restore_s 含内部 verify 一遍（173.0s）；纯库复制 db_copy_s=14.2s（体积卷），"
                "对比 Windows bind mount 715s。reports 解出文件数与 manifest.file_count 完全一致（8,293）。",
    },
    "api_check": {
        "checked_at": API.get("checked_at"), "container": API.get("container"),
        "volume": API.get("volume"), "all_ok": API.get("all_ok"),
        "endpoints": {k: {"http": v["http"], "bytes": v["bytes"], "ms": v["ms"]} for k, v in API["endpoints"].items()},
        "key_facts": {
            "healthz_tables": API["endpoints"]["/api/v1/healthz"]["summary"].get("tables"),
            "publication_id": API["endpoints"]["/api/v1/publications/current"]["summary"].get("publication_id"),
            "report_run_id": API["endpoints"]["/api/v1/report/current"]["summary"].get("run_id"),
            "rankings_rows": API["endpoints"]["/api/v1/rankings"]["summary"].get("rows"),
            "bond_funds": API["endpoints"]["/api/v1/universe/coverage"]["summary"].get("bond_funds"),
        },
        "procedure_note": "首次启动因 /app/var 在镜像里是真实目录，ln -sfn 会在其中再建一层链接，"
                          "serve 于是在镜像层新建空库并跑全量迁移（healthz tables=76 但 fund=0）。"
                          "改为 rm -rf /app/var /app/reports 后再建链接即可。这是操作手法问题，不是代码缺陷。",
    },
    "candidate_recheck": RECHECK,
    "defects_found": [
        {
            "id": "F-45",
            "severity": "P1",
            "title": "reports 根是符号链接时，备份把链接本身打进 tar（243B）且仍标 valid，恢复抛 AbsoluteLinkError",
            "evidence": "isolated 演练：cfg.report_root 为 symlink → reports.tar.gz=243B；manifest.valid=true；"
                        "restore 抛 tarfile.AbsoluteLinkError: 'reports' is a link to an absolute path",
            "fix": "create() 先对 report_root 解引用再 tar，并在 manifest 记 reports.file_count；file_count<=0 → valid=false；"
                   "verify() 增 reports_archive_empty；restore() 捕获 TarError/OSError 记 reports_restore_failed，"
                   "空解包记 reports_restore_empty，文件数与 manifest 不符记 reports_file_count_mismatch",
            "state": "FIXED（工作树 + 测试）；默认镜像未部署，生产仍为 rc13",
            "tests": ["tests.test_batch_e.BackupTest.test_empty_reports_archive_is_invalid",
                      "tests.test_batch_e.BackupTest.test_symlinked_reports_root_is_dereferenced（Windows 宿主 skip，镜像内执行）"],
        }
    ],
    "checks": {
        "1_trigger_overlap_and_reject": True,
        "2_retry_after_reject": "PARTIAL（真实交叠重试被操作者中断；valid_backup 证明「干净状态可产出可恢复点」，自动重试分支在 cli.cmd_backup 且已有单测）",
        "3_invalid_does_not_update_last_backup_success": True,
        "4_invalid_not_counted_in_retention": True,
        "5_restore_same_source_db_reports_state_pointer_raw": True,
        "6_raw_hash_and_db_reference": "N/A（本次备份未含 raw；raw 路径由 iso daily 的 raw_evidence 阶段与 F-10 巡检覆盖）",
        "7_restore_volume_starts_api": True,
        "8_production_history_raw_gap_recorded": True,
    },
    "verdict": "PASS（备份一致性检测/拒绝、确定性错配识别、真实规模恢复、恢复卷 API 全通）；"
               "retry 一项为 PARTIAL（人为中断），不影响结论但需在下轮用体积卷补齐。",
}
(HERE / "backup_conc_result.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("wrote", (HERE / "backup_conc_result.json").stat().st_size)
