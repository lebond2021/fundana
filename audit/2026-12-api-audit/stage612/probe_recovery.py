
# -*- coding: utf-8 -*-
"""P0 F-80 恢复能力：宿主侧备份清单 + 演练证据 + 结论。"""
import json, os, glob, datetime
ROOT = r"C:/Users/nick/Documents/fund/fund"
BK = os.path.join(ROOT, "backups")
LIVE = os.path.join(ROOT, "audit/2026-12-api-audit/stage612/tmp/recovery_live.json")
DRILL = os.path.join(ROOT, "audit/2026-12-api-audit/stage66/restore_drill_result.json")
live = json.load(open(LIVE, encoding="utf-8"))

def pkg(p):
    m = os.path.join(p, "manifest.json")
    d = {"path": os.path.relpath(p, ROOT).replace("\\", "/"), "name": os.path.basename(p)}
    if os.path.exists(m):
        j = json.load(open(m, encoding="utf-8"))
        dbj = j.get("db") or {}
        art = {x.get("name"): x.get("bytes") for x in (j.get("artifacts") or []) if isinstance(x, dict)}
        d.update({
            "manifest_bytes": os.path.getsize(m),
            "created_at": j.get("created_at"),
            "elapsed_s": j.get("elapsed_s"),
            "schema_version": dbj.get("schema_version"),
            "generation": dbj.get("generation"),
            "publication_id": dbj.get("publication_id"),
            "published_nav_as_of": dbj.get("published_nav_as_of"),
            "funds": dbj.get("funds"), "nav_rows": dbj.get("nav_rows"),
            "quick_check": dbj.get("quick_check"),
            "image": (j.get("app") or {}).get("image"),
            "image_id": (j.get("app") or {}).get("image_id"),
            "valid": j.get("valid"),
            "consistency": j.get("consistency"),
            "artifacts": art,
            "total_bytes": sum(v for v in art.values() if isinstance(v, int)),
            "has_raw": any("raw" in str(k) for k in art),
            "has_reports": any("reports" in str(k) for k in art),
            "has_state": any("state" in str(k) for k in art),
            "has_config": os.path.isdir(os.path.join(p, "config")),
        })
    else:
        d["manifest"] = None
    d["protected"] = os.path.exists(os.path.join(p, "PROTECTED"))
    dbp = os.path.join(p, "fundana.db")
    d["db_bytes_on_disk"] = os.path.getsize(dbp) if os.path.exists(dbp) else 0
    d["dir_bytes"] = sum(os.path.getsize(os.path.join(dp, fn)) for dp, _, fs in os.walk(p) for fn in fs)
    return d

import re
cand = [p for p in glob.glob(os.path.join(BK, "*")) if os.path.isdir(p)
        and re.match(r"^\d{8}T\d{6}", os.path.basename(p))]
pkgs = [pkg(p) for p in cand]
pkgs.sort(key=lambda d: d["name"], reverse=True)
recent = pkgs[:6]
drill = json.load(open(DRILL, encoding="utf-8")) if os.path.exists(DRILL) else None

mig = live["migration_count"]
latest = live["migration_latest"]["version"]
post_pkg = [d for d in pkgs if d.get("schema_version") and d["schema_version"] >= "0060"]
out = {
 "generated_at": "2026-12-11T10:59:00+08:00", "git_sha": "fcd9d19", "source": "production-readonly",
 "live": live,
 "backups_root": "backups/",
 "recent_packages": recent,
 "packages_with_schema_ge_0060": post_pkg,
 "restore_drill": {
   "evidence_path": "audit/2026-12-api-audit/stage66/restore_drill_result.json",
   "exists": drill is not None,
   "package": (drill or {}).get("package"),
   "package_bytes": (drill or {}).get("package_bytes"),
   "ok": ((drill or {}).get("restore") or {}).get("ok"),
   "problems": ((drill or {}).get("restore") or {}).get("problems"),
   "restore_s": ((drill or {}).get("restore") or {}).get("restore_s"),
   "db_copy_s": ((drill or {}).get("restore") or {}).get("db_copy_s"),
   "startable": ((drill or {}).get("restore") or {}).get("startable"),
   "recovery_point": (drill or {}).get("recovery_point"),
   "api_start": (drill or {}).get("api_start"),
   "first_attempt": (drill or {}).get("first_attempt"),
   "post_restore_migration": (drill or {}).get("post_restore_migration"),
   "raw_files": ((drill or {}).get("restore") or {}).get("raw_files"),
   "report_files": ((drill or {}).get("restore") or {}).get("report_files"),
   "raw_bytes": ((drill or {}).get("restore") or {}).get("raw_bytes"),
   "recorded_in": "audit/reports/current/audit_report.md:275-291",
   "known_pitfall": "首次以 user 10001 恢复失败 PermissionError: '/restore/var'，必须 --user 0 再 chown 10001"},
 "migration_gap": {"db_latest": latest, "db_migration_count": mig,
                   "newest_backup_schema": recent[0].get("schema_version") if recent else None,
                   "gap_versions": ["0060", "0061_corporate_action.sql", "0062_split_factor_shares.sql", "0063_fund_lifecycle.sql"]},
 "restore_path": {
   "entrypoint": "deploy/docker/entrypoint.sh:15-16 —— 仅当库为空时执行 bootstrap --migrate；非空库不迁移",
   "cli_migrate": "fundana/cli.py 的 bootstrap/collect/screen/publish/verify 等命令都调用 db.migrate(conn)，cmd_serve 不调用",
   "consequence": "把 0059 包恢复回 /app/var 后直接 serve，会以 0059 schema 跑 0063 代码（缺 fund_lifecycle_state 等表/列），必须手工跑一次 migrate"},
 "verdict": {
   "can_restore_to_matching_schema": "yes-with-manual-migrate",
   "can_restore_to_current_data_state": "no",
   "reason": [
     "最近可用完整包 20261211T074346-daily 是 schema 0059 / gen100 / image fundana:1.0.15，落后当前 4 个迁移（0060-0063）",
     "0061 corporate_action 事件表、0062 split_factor 反转（净值倍数→份额倍数）、0063 fund_lifecycle_state 9,215 行数据都在包外，恢复后必须重跑采集与 lifecycle 阶段重建",
     "0062 是数据改写型迁移（UPDATE ... SET split_factor=ROUND(1.0/split_factor,6)），对已迁移库重放会二次反转；恢复 0059 包后迁移是首次应用，安全，但不可对当前库重跑",
     "恢复后 serve 不会自动迁移（cmd_serve 无 db.migrate），必须手工执行一次迁移命令，否则运行期报缺表",
     "0060-0063 段没有演练记录；最近一次完整演练是 2026-12-10 的 0050→0055（stage66/restore_drill_result.json）",
     "卷内还留着 fundana-backup-20261208T1320.db（7.39GB，与主库同目录），恢复/拷贝时容易误用旧库，且占用双份空间"],
   "rto_estimate_s": 480,
   "rto_basis": "stage66 演练 restore_s=477.8（8.16GB 包），当前库 8.72GB 按同速率约 510s，加迁移与 lifecycle 重跑另计"},
}
print(json.dumps(out, ensure_ascii=False, indent=1))