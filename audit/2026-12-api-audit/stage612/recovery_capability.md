# 恢复能力取证（P0 / F-80）

生成：2026-12-11 10:59 +08:00 · git fcd9d19 · production-readonly + 宿主 backups/
证据：`recovery_capability.json`（probe_recovery_live.py / probe_recovery.py）

## 结论

1. **能否恢复到与当前 schema 匹配的状态：yes（但需手工迁移）；能否恢复到当前数据状态：no**。最近可用完整包是 20261211T074346-daily，schema **0059_metric_risk_evidence.sql** / gen100 / fundana:1.0.15；当前库已是 **0063_fund_lifecycle.sql**，落后 4 个迁移（0060–0063）。
2. **包外数据**：0061 corporate_action 事件（当前 701 行）、0062 split_factor 反转（净值倍数→份额倍数）、0063 fund_lifecycle_state（当前 9,215 行）都不在任何备份里——**不存在 schema ≥0060 的备份包**（packages_with_schema_ge_0060 = 0）。恢复后必须重跑采集与 lifecycle 阶段重建。
3. **恢复后 serve 不会自动迁移**：deploy/docker/entrypoint.sh:15-16 只在空库时 bootstrap --migrate；cli.py 各命令都调 db.migrate，但 cmd_serve 不调。把 0059 包放回 /app/var 直接起服务，会以 0059 schema 跑 0063 代码（缺 fund_lifecycle_state 等表），必须手工跑一次迁移。
4. **0062 是数据改写型迁移**（UPDATE fund_corporate_action SET split_factor=ROUND(1.0/split_factor,6) WHERE event_type IN ('split','convert')），对已迁移库重放会二次反转；恢复 0059 包后首次应用是安全的，但绝不能在当前库重跑。
5. **最近一次成功演练是 2026-12-10 的 0050→0055**（audit/2026-12-api-audit/stage66/restore_drill_result.json）：包 backups/prod-pre103/20261210T115624-pre-1.0.3（8.16GB），restore ok=true、problems=[]、restore_s=477.8、db_copy_s=466.2、startable=true，迁移 0051–0055 后 78 张表与生产逐名一致。**0060–0063 段没有任何演练记录**。
6. **演练已知坑**：首次以 user 10001 恢复失败 PermissionError: '/restore/var'，必须 --user 0 再 chown 10001。RTO 估算约 480–510 秒（按 8.16GB/477.8s 线性外推 8.72GB），迁移与 lifecycle 重跑另计。

## 现状

| 项 | 值 |
|---|---|
| 库文件 | 8,723,578,880 B（8.72GB），WAL 0（已 checkpoint），shm 32,768 |
| schema_migration | 63 条，最新 0063_fund_lifecycle.sql（2026-12-11T10:27:15）|
| 表数 | 82 |
| 磁盘 | 总 1,081GB / 可用 943GB |
| 卷内遗留 | fundana-backup-20261208T1320.db 7.39GB（同目录双份，占 16.1GB）|

## 最近 5 个包

| 包 | schema | gen | db 字节 | 含 raw | PROTECTED | valid | 镜像 |
|---|---|---|---|---|---|---|---|
| 20261211T074346-daily | 0059 | 100 | 8,707,940,352 | 是 | 否 | true | fundana:1.0.15 |
| 20261210T220640-pre-1.0.11 | 0058 | 97 | 8,299,970,560 | 是 | 是 | true | — |
| 20261210T213359-daily | **无 manifest** | — | 8,299,970,560 | — | 否 | — | — |
| 20261210T182952-pre-1.0.8 | 0058 | 97 | 8,292,167,680 | 否 | 是 | true | — |
| 20261210T080503-daily | 0050 | 96 | 7,821,189,120 | 否 | 否 | — | — |

## 与任务书冲突

- 任务书假定「有 0062/0063 之后的备份可回滚」；实际最新包仍是 0059，0060–0063 处于**无回滚点**状态。
