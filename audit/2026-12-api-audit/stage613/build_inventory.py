# -*- coding: utf-8 -*-
import json, pathlib, subprocess

base = pathlib.Path("audit/2026-12-api-audit/stage613")
raw = json.loads((base / "_verify_raw.json").read_text(encoding="utf-8"))

pkgs = []
for p in raw["packages"]:
    files = {f["path"]: f for f in p["files"]}
    on_disk = sum(f["bytes"] for f in p["files"])
    entry = {
        "path": "backups/" + p["package_dir"],
        "manifest_path": "backups/" + p["manifest_path"],
        "created_at": p["created_at"],
        "schema_version": p["schema_version"],
        "generation": p["generation"],
        "publication_id": p["publication_id"],
        "publication_status": p["publication_status"],
        "nav_as_of": p["nav_as_of"],
        "nav_rows": p["nav_rows"],
        "funds": p["funds"],
        "quick_check_from_manifest": p["quick_check"],
        "manifest_valid_field": p["valid"],
        "protected_marker_file": p["protected_marker"],
        "protected_marker_text": p["protected_marker_text"],
        "manifest_protected_field": p["manifest_protected_field"],
        "includes_raw": p["has_raw_tar"],
        "has_reports_tar": "reports.tar.gz" in files,
        "has_state_tar": "state.tar.gz" in files,
        "has_config": all(("config/" + n) in files for n in ("app.yaml", "source_registry.yaml", "field_policy.yaml")),
        "manifest_total_bytes": p["manifest_total_bytes"],
        "on_disk_bytes": on_disk,
        "on_disk_minus_manifest": on_disk - p["manifest_total_bytes"],
        "image": p["image"] or None,
        "db": {
            "bytes": files["fundana.db"]["bytes"],
            "manifest_sha256": files["fundana.db"]["manifest_sha256"],
            "recomputed_sha256": files["fundana.db"]["sha256"],
            "sha_match": files["fundana.db"]["sha_match"],
            "rehash_seconds": files["fundana.db"]["hash_s"],
        },
        "artifacts_sha256_all_match": all(f.get("sha_match", True) for f in p["files"]),
        "artifacts_size_all_match": all(f.get("size_match", True) for f in p["files"]),
        "file_count": len(p["files"]),
    }
    pkgs.append(entry)

deleted = [
  {
    "path": "backups/prod-pre102/20261208T205752-pre-1.0.2",
    "created_at": "2026-12-08T20:57:52+08:00",
    "created_window": "2026-12-08 20:57–21:20（production_acceptance_log.md:98）",
    "total_bytes": 7621335629,
    "elapsed_s": 1387.5,
    "schema_version": "0043_publication_attempt.sql（stage6 直读 db）；stage5 记录恢复点 0045，疑为恢复后迁移态",
    "generation": 94,
    "nav_as_of": "2026-12-07",
    "protected": True,
    "protected_evidence": "audit/reports/current/production_acceptance_log.md:98「（迁移前，含 raw，PROTECTED）」；audit/reports/archive/stage5/stage5_production_readiness.md:26「已打 PROTECTED」",
    "includes_raw": True,
    "deleted_at": "2026-12-11 13:19–14:34:11（窗口）",
    "deletion_evidence": "audit/reports/current/audit_report.md:1376 删除清单第 2 行",
    "deletion_reason_in_report": "pre-1.0.2 保护点，schema 0045 gen94，已被 pre-1.0.19 取代",
    "residual_recovery": "仅生产卷内未受管的库副本 fundana-backup-20261208T1320.db（0043 / gen93 / nav 2026-12-07，7,388,958,720B，无 reports/state/raw、无 manifest、无 sha 校验）"
  },
  {
    "path": "backups/prod-pre103/20261210T115624-pre-1.0.3",
    "created_at": "2026-12-10T11:56:24+08:00",
    "created_window": "11:56:24 起 1,380.2s，约 12:32 完成（production_acceptance_log.md:396）",
    "total_bytes": 8162956038,
    "elapsed_s": 1380.2,
    "schema_version": "0050_publication_recovery.sql",
    "generation": 96,
    "nav_as_of": "2026-12-09",
    "protected": True,
    "protected_evidence": "production_acceptance_log.md:397「verify ok=true、problems=[]；touch PROTECTED」；audit_report.md:275「PROTECTED 标记，不参与 prune」",
    "includes_raw": True,
    "restore_drill": "audit/2026-12-api-audit/stage66/restore_drill_result.json：ok=true problems=[] restore_s=477.8 startable=true",
    "deleted_at": "2026-12-11 13:19–14:34:11（窗口）",
    "deletion_evidence": "audit/reports/current/audit_report.md:1377",
    "deletion_reason_in_report": "pre-1.0.3 保护点，schema 0050",
    "residual_recovery": "0050 仍有降级包 backups/20261210T080503-daily（无 state/raw、非 PROTECTED、valid 字段缺失）"
  },
  {
    "path": "backups/prod-pre104/20261210T140017-pre-1.0.4",
    "created_at": "2026-12-10T14:00:17+08:00",
    "created_window": "14:00 起 27 分钟（production_acceptance_log.md:439）",
    "total_bytes": 8451263349,
    "elapsed_s": 1620,
    "schema_version": "0055_nav_fusion_retraction.sql（推导：1.0.3 于 12:33 迁到 0055，1.0.4 的 0056/0057 于 16:19 才应用）",
    "generation": 96,
    "nav_as_of": "2026-12-09",
    "protected": True,
    "protected_evidence": "audit/2026-12-api-audit/stage67/build_stage67.py:22-24「protected: True」；audit_report.md:449「标 PROTECTED」",
    "includes_raw": True,
    "artifact_bytes": {"raw.tar.gz": 109261817, "reports.tar.gz": 58750075, "state.tar.gz": 176263471},
    "deleted_at": "2026-12-11 13:19–14:34:11（窗口）",
    "deletion_evidence": "audit/reports/current/audit_report.md:1378",
    "deletion_reason_in_report": "pre-1.0.4 保护点，schema 0055",
    "residual_recovery": "无。现存最老 schema 为 0050，0055 无任何残留包/副本"
  }
]

out = {
  "stage": "6.13",
  "generated_at": "2026-12-11T15:3x+08:00",
  "source": "host filesystem read-only + production db read-only probe",
  "repo": "C:/Users/nick/Documents/fund/fund",
  "scope_note": "只读：未删除、未恢复、未修改任何备份或生产库；sha256 为本次重算，quick_check 取自 manifest 未重跑",
  "backups_root_entries": 7,
  "packages": pkgs,
  "deleted_packages": deleted,
  "production_state": {
    "db_path_in_container": "/app/var/db/fundana.db",
    "migration_count": 64,
    "latest_migration": {"version": "0064_coverage_evidence_and_guard.sql", "applied_at": "2026-12-11T14:22:13+08:00"},
    "publication": {"generation": 100, "publication_id": "19d13f5a71a5469fa7a93078370b418a", "status": "committed"},
    "funds": 9215,
    "nav_rows": 10460360,
    "images": ["fundana:1.0.19 (e4363c43529a)", "fundana:1.0.18 (de1da6d1f3d9)"],
    "recovery_point_ledger_rows": 1
  }
}
(base / "backup_inventory.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("wrote", base / "backup_inventory.json", len(pkgs), "packages")
