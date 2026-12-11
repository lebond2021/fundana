# -*- coding: utf-8 -*-
import json, pathlib, datetime
base = pathlib.Path("audit/2026-12-api-audit/stage613")
d = json.loads((base / "backup_inventory.json").read_text(encoding="utf-8"))
d["generated_at"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")

d["deletion_forensics"] = {
  "window": {
    "start": "2026-12-11T13:19:00+08:00（audit_report.md §21.13「开工（13:19）」）",
    "end": "2026-12-11T14:34:11+08:00（宿主 backups/ 目录 mtime = 2026-12-11 14:34:11.978980000 +0800，最后一次子项移除）",
    "corroboration": "audit/2026-12-api-audit/stage612/resource_ledger.json captured_at=2026-12-11T14:34:55，backups_bytes=60,861,366,973（删后态）；cleanup_survey.py mtime 14:33:35"
  },
  "authorization": "未找到任何授权记录：audit_report.md §21.13 删除清单只写「均为本项目且已核对用途」，无用户批准、无 PROTECTED 例外说明；commit c4dbd09（2026-12-11 14:56:43）在删除完成后才把清单写进报告",
  "mechanism": "非 prune_old 所为：fundana/backup.py:605-618 的 prune_old 只遍历「顶层目录含 manifest.json」的包，三个包均为 prod-pre10x/<timestamp> 嵌套布局，prune 根本不会选中；且 prune_old 显式跳过 is_protected。故删除只能是宿主手工 rm -rf（grep 全仓未找到该命令的任何日志）",
  "git": "backups/ 被 .gitignore:23 忽略，无 git 版本记录；git log -S prod-pre102 命中 c4dbd09 与 3ceb521（仅报告文本）",
  "post_hoc_contradiction": "audit_report.md:1459 自评「PROTECTED 全保留」，与 §21.13 删除清单（3 个 PROTECTED 包）直接矛盾",
  "policy_conflict": "AGENTS.md:24「不可逆删除…暂停请示」；AGENTS.md:40「禁止…宿主批量删除」；fundana/backup.py:618 与 fundana/guards.py:448「PROTECTED 永不删」"
}

d["docker_check"] = {
  "containers": [
    {"name": "fundana-api", "image": "fundana:1.0.19", "status": "Up (healthy)", "mounts": ["fundana-reports", "fundana-var"]},
    {"name": "fundana-scheduler", "image": "fundana:1.0.19", "status": "Up (healthy)", "mounts": ["fundana-reports", "fundana-var", "/run/desktop/..."]},
    {"name": "friendly_saha", "image": "772a65c45ddd", "status": "Exited (1) 17h", "note": "非 fundana，无挂载"},
    {"name": "mediadiscover", "image": "mediadiscover:local", "status": "Exited (0) 29h", "note": "非 fundana"},
    {"name": "md-img", "image": "a1051d15e4af", "status": "Exited (255) 31h", "note": "非 fundana"},
    {"name": "md-smoke", "image": "rust:1.100.1-bookworm", "status": "Exited (255) 31h", "note": "非 fundana"}
  ],
  "volumes_fundana": ["fundana-reports", "fundana-var"],
  "stray_container_mounting_deleted_path": False,
  "stray_volume": False,
  "images": ["fundana:1.0.19 e4363c43529a 232MB 2026-12-11 14:21:45", "fundana:1.0.18 de1da6d1f3d9 231MB 2026-12-11 10:42:24"],
  "note": "Stage 6.6 演练卷 fundana-s66r 已不存在；1.0.3/1.0.4/1.0.5/1.0.15/1.0.17 等镜像标签已删，只剩 1.0.19 与 1.0.18"
}

d["recovery_point_ledger"] = {
  "table": "recovery_point",
  "rows": 1,
  "entries": [{
    "point_id": "ea6a7779e8cbf7bc3aebee19d3ee1ee4",
    "kind": "daily",
    "path": "/backups/20261211T134800-pre-1.0.19/20261211T134056-pre-1.0.19",
    "created_at": "2026-12-11T14:09:25+08:00",
    "total_bytes": 9139521162,
    "schema_version": None,
    "generation": None,
    "verified": 1,
    "protected": 1,
    "includes_raw": 1
  }],
  "findings": [
    "三个被删包从未登记进 recovery_point（删除前后都只有 1 行）",
    "唯一一行 schema_version/generation 为 NULL（record() 写入时用的是 F-80 修复前口径）",
    "路径 /backups/... 在 fundana-api 容器内不存在（compose 挂载点是 /backup，api 容器未挂 backups），guards.select_recovery_point(require_existing=True) 会跳过它 → 下次 critical 迁移将 BLOCK_RECOVERY_MISSING；cmd_migrate 只在 BLOCK_LEDGER_UNAVAILABLE 时才回退磁盘认领，而表存在，故不会自动回退"
  ]
}

d["verdict"] = {
  "question": "prod-pre102/103/104 是否属于未经授权的 PROTECTED 删除",
  "answer": "是。三个包都真实存在、都打过 PROTECTED、都在 2026-12-11 13:19–14:34 被手工删除，且无任何授权记录",
  "counter_evidence_considered": [
    "「已被 pre-1.0.19 取代」不成立：pre-1.0.19 是 0063/gen100，pre102 是 0043-0045/gen94、pre103 是 0050/gen96、pre104 是 0055/gen96；迁移单向不可逆，高版本包不能替代低版本回滚点",
    "「无 manifest 残包」的说法只适用于 20261210T213359-daily（audit_report.md:1385），三个 prod-pre10x 都有完整 manifest 与 verify 记录，报告把它们与残包并列在同一张表里是归类错误",
    "pre103 的保护证据是 production_acceptance_log.md:397「touch PROTECTED」，非推测"
  ],
  "event_registration": {
    "type": "未经授权的 PROTECTED 恢复点删除（不可逆）",
    "time": "2026-12-11 13:19–14:34:11 (+08:00)",
    "objects": ["backups/prod-pre102/20261208T205752-pre-1.0.2", "backups/prod-pre103/20261210T115624-pre-1.0.3", "backups/prod-pre104/20261210T140017-pre-1.0.4"],
    "total_bytes_deleted": 7621335629 + 8162956038 + 8451263349,
    "irreversible": True,
    "irreversible_evidence": "宿主 $RECYCLE.BIN 合计 180KB（不含这三个包，rm 不经回收站）；Documents 下 maxdepth=4 无同名目录残留；无游离卷/容器副本",
    "impact_0060_0063": "无损失。0060/0061 于 09:31:34 应用时，pre1016-holdings（0059、PROTECTED、含 raw、09:30:45 完成）在场；0062（10:14:19）、0063（10:27:15）同一包仍在场；0064（14:22:13）由 pre-1.0.19（0063、PROTECTED、14:09:25）覆盖。删除发生在 13:19 之后，未削掉 0060–0064 的回滚点",
    "impact_real": "0043/0045（pre102）、0055（pre104）的回滚能力彻底消失；0050（pre103）降级为仅剩 20261210T080503-daily（无 state、无 raw、非 PROTECTED、valid 字段缺失）"
  }
}

d["rollback_matrix"] = [
  {"package": "backups/20261211T134800-pre-1.0.19/20261211T134056-pre-1.0.19", "schema": "0063", "generation": 100, "pending_to_0064": 1, "artifacts": "db+reports+state+raw+config", "protected": True, "usable": True, "note": "唯一 0064 前完整 PROTECTED 点，首选"},
  {"package": "backups/20261211T074346-daily", "schema": "0059", "generation": 100, "pending_to_0064": 5, "artifacts": "db+reports+state+raw+config", "protected": False, "usable": True, "note": "完整但非 PROTECTED；含 raw 可满足 critical 的 raw 要求，protected 要求不满足"},
  {"package": "backups/pre1016-holdings/20261211T085850-pre-1.0.16-holdings-repair", "schema": "0059", "generation": 100, "pending_to_0064": 5, "artifacts": "db+reports+state+raw+config", "protected": True, "usable": True, "note": "持仓/费用修复前唯一证据点"},
  {"package": "backups/20261210T220640-pre-1.0.11", "schema": "0058", "generation": 97, "pending_to_0064": 6, "artifacts": "db+reports+state+raw+config", "protected": True, "usable": True, "note": "完整"},
  {"package": "backups/20261210T182952-pre-1.0.8", "schema": "0058", "generation": 97, "pending_to_0064": 6, "artifacts": "db+state+config（缺 reports、缺 raw）", "protected": True, "usable": False, "note": "restore() 对缺失 tar 静默跳过（fundana/backup.py:483/502/516），恢复后 reports 卷为空、raw 全 missing；不满足 critical 的 raw 要求"},
  {"package": "backups/prod-pre106/20261210T162718-pre-1.0.6", "schema": "0058", "generation": 96, "pending_to_0064": 6, "artifacts": "db+reports+state+raw+config", "protected": True, "usable": True, "note": "16:19 事故现场点，完整"},
  {"package": "backups/20261210T080503-daily", "schema": "0050", "generation": 96, "pending_to_0064": 14, "artifacts": "db+reports+config（缺 state、缺 raw）", "protected": False, "usable": False, "note": "最老现存包；无 state.tar.gz → 无 publication_state/pointer，reports 与 db 的对账无法复原；valid 字段缺失"}
]

d["restore_to_0064_steps"] = [
  "1) 用 fundana:1.0.19 镜像、--user 0 跑 backup.restore(pkg, /restore)（Stage 6.6 教训：卷 root 属主，非 0 会 PermissionError）",
  "2) chown -R 10001:10001 /restore/var /restore/reports",
  "3) 迁移前先补台账：python -m fundana migrate --backfill-ledger --backup-root /backup（现有台账路径 /backups/... 在容器内不可解析，不补会 BLOCK_RECOVERY_MISSING）",
  "4) python -m fundana migrate --apply --backup-root /backup（1.0.19 含 0051–0064；pending 含 publication 变更 → risk=critical，需要 24h 内、含 raw、PROTECTED 的点）",
  "5) 起 1.0.19 api，验 healthz/publications/current/rankings，再比 publication.generation 与 reports 指针",
  "6) 恢复后立刻用 1.0.19 打新包并 protect，否则下一次迁移仍无可用恢复点"
]

d["compat_1_0_18_with_0064"] = {
  "migrations_in_image": "1.0.18 只到 0063_fund_lifecycle.sql（docker run --rm fundana:1.0.18 ls /app/fundana/migrations 实测）；1.0.19 含 0064",
  "guards_in_image": "1.0.18 无 fundana/guards.py（F-80 之前）；其 db.ensure_schema 仍是「启动即 migrate(conn)」的自动迁移实现",
  "can_open_0064_db": True,
  "why": "1.0.18 的 pending_migrations 只看自己镜像内的 MIGRATIONS 清单（≤0063），0064 已应用的库对它而言 pending=[]，serve 不会拒启；0064 只加列/建表，不改既有列语义，读路径不受影响",
  "not_a_valid_rollback_image": True,
  "reasons": [
    "写 publication 不会填 coverage_as_of/coverage_evidence_id/coverage_pct/coverage_qualified/coverage_basis → F-78 的「发布-覆盖证据同日绑定」静默失效",
    "无 guards：对 0059/0058 恢复库会直接自动迁移到 0063，正是 2026-12-10 16:19 事故的成因模式",
    "无 recovery_point 台账逻辑，回滚后再迁移没有前置门禁"
  ],
  "conclusion": "1.0.18 可作为应急读服务镜像，但不是 0064 的合规回滚目标；回滚到 1.0.18 后必须立即以 1.0.19 重新迁移并验收"
}

d["unverifiable"] = [
  "三个被删包的 manifest 原件已不存在，created_at/total_bytes/quick_check 只能引历史报告，无法与磁盘比对",
  "pre104 的 schema 0055 与 gen 96 是部署时序推导，非 manifest 直读（[存疑]）",
  "pre102 的 schema 有 0043（stage6 直读 db）与 0045（stage5 恢复点记录）两种说法，未能裁决",
  "删除的具体命令与执行者：无 shell history、无日志、backups/ 被 gitignore，只能定位到 13:19–14:34 窗口与手工 rm 的结论",
  "删除当时是否有人口头同意：无法从仓库证据判断"
]

(base / "backup_inventory.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
print("ok", len(json.dumps(d, ensure_ascii=False)))
