# Stage 6.13 · 保护备份删除复核（只读取证）

- 生成时间：2026-12-11 15:29 (+08:00)　|　手段：宿主只读重算 sha256 + 生产库只读探针（`mode=ro`）
- 未做：未删除、未恢复、未写库、未重跑 quick_check（一律取 manifest 原值）
- 产出：`audit/2026-12-api-audit/stage613/backup_inventory.json` + `backup_inventory.md`（本文件）

## 0. 结论先行

1. **prod-pre102 / prod-pre103 / prod-pre104 确实存在过，三个都打过 PROTECTED**，于 **2026-12-11 13:19–14:34:11** 被手工删除，仓库内**没有任何授权记录** → 判定：**未经授权的 PROTECTED 删除，登记为真实事件**。
2. **0060–0064 的回滚点没有因此丢失**：0060/0061（09:31:34）、0062（10:14:19）、0063（10:27:15）由 pre1016-holdings 覆盖；0064（14:22:13）由 pre-1.0.19 覆盖。删除发生在这些迁移之后。
3. 真正损失的是**低版本回滚能力**：0043–0045（pre102）、0055（pre104）彻底消失；0050（pre103）降级为只剩一个无 state/无 raw 的 daily 包。
4. 现存 7 包 **sha256 全部复算一致、无损坏**；但只有 4 个能恢复到 0064，2 个缺件，1 个（0050 daily）是半成品。
5. 1.0.18 **能打开 0064 库**（迁移清单只到 0063，pending 为空，不拒启），但**不是合规回滚镜像**：无 guards、启动即自动迁移、写 publication 不填 coverage_* 字段。

## 1. 现存 7 个包逐项核对

### 1.1 身份与状态（manifest.json 原值）

| # | 包 | created_at | schema_version | gen | publication_id | nav_as_of | nav_rows | valid | PROTECTED | raw.tar.gz |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `backups/20261210T080503-daily` | 2026-12-10T08:35:36+08:00 | 0050_publication_recovery.sql | 96 | 25b882d696c04f74851e5d525a0e75fa | 2026-12-09 | 10,452,044 | 字段缺失 | 无 | 无 |
| 2 | `backups/20261210T182952-pre-1.0.8` | 2026-12-10T18:59:38+08:00 | 0058_threshold_evidence.sql | 97 | 908d533c7a444b9ca30bdd2b9fec6890 | 2026-12-09 | 10,452,573 | true | 有 | 无 |
| 3 | `backups/20261210T220640-pre-1.0.11` | 2026-12-10T22:34:49+08:00 | 0058_threshold_evidence.sql | 97 | 908d533c7a444b9ca30bdd2b9fec6890 | 2026-12-09 | 10,460,330 | true | 有 | 有 |
| 4 | `backups/20261211T074346-daily` | 2026-12-11T08:07:47+08:00 | 0059_metric_risk_evidence.sql | 100 | 19d13f5a71a5469fa7a93078370b418a | 2026-12-10 | 10,460,360 | true | 无 | 有 |
| 5 | `backups/20261211T134800-pre-1.0.19/20261211T134056-pre-1.0.19` | 2026-12-11T14:09:25+08:00 | 0063_fund_lifecycle.sql | 100 | 19d13f5a71a5469fa7a93078370b418a | 2026-12-10 | 10,460,360 | true | 有 | 有 |
| 6 | `backups/pre1016-holdings/20261211T085850-pre-1.0.16-holdings-repair` | 2026-12-11T09:30:45+08:00 | 0059_metric_risk_evidence.sql | 100 | 19d13f5a71a5469fa7a93078370b418a | 2026-12-10 | 10,460,360 | true | 有 | 有 |
| 7 | `backups/prod-pre106/20261210T162718-pre-1.0.6` | 2026-12-10T16:53:25+08:00 | 0058_threshold_evidence.sql | 96 | 25b882d696c04f74851e5d525a0e75fa | 2026-12-09 | 10,452,573 | true | 有 | 有 |

- 3 项是**嵌套布局**（5/6/7），包本体在 `<wrapper>/<timestamp>-<label>/` —— 这正是 `prune_old` 永远碰不到它们的原因（见 §2.3）。
- `includes_raw`：manifest 无此字段（F-80 前的包），一律以 `raw.tar.gz` 实际存在为准。缺 raw 的只有 #1、#2。
- PROTECTED 标记文件 39B，**不计入 manifest `total_bytes`** —— 这就是 §1.2 里 `磁盘−manifest = +39` 的唯一来源。

### 1.2 完整性与 sha256（本次只读重算）

| # | 包 | manifest total_bytes | 磁盘字节 | 差 | 文件数 | db 字节 | db sha256（前12） | 一致 | 耗时 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 20261210T080503-daily | 7,879,958,696 | 7,879,958,696 | 0 | 5 | 7,821,189,120 | c87f3bed9ce6 | 是 | 7.0s |
| 2 | 20261210T182952-pre-1.0.8 | 8,477,031,869 | 8,477,031,908 | +39 | 6 | 8,292,167,680 | 5e07d94c8d71 | 是 | 10.9s |
| 3 | 20261210T220640-pre-1.0.11 | 8,662,814,726 | 8,662,814,765 | +39 | 8 | 8,299,970,560 | 8d791759825e | 是 | 11.1s |
| 4 | 20261211T074346-daily | 9,118,834,733 | 9,118,834,733 | 0 | 7 | 8,707,940,352 | 99d15321bc8e | 是 | 11.8s |
| 5 | 20261211T134800-pre-1.0.19/… | 9,139,521,162 | 9,139,521,201 | +39 | 8 | 8,723,578,880 | b1ed5d979e6b | 是 | 12.0s |
| 6 | pre1016-holdings/… | 9,118,834,734 | 9,118,834,773 | +39 | 8 | 8,707,940,352 | 99d15321bc8e | 是 | 12.3s |
| 7 | prod-pre106/… | 8,464,351,105 | 8,464,351,144 | +39 | 8 | 8,118,583,296 | 5bde83d17252 | 是 | 11.1s |

- **7/7 包的 db 与全部 artifact（reports/state/raw/config）sha256 与 size 全部一致**，合计复算约 58.2GB，无一处不符。
- **#4 与 #6 db 完全相同**（同 sha256、同 8,707,940,352B），只有 reports.tar.gz 不同（`9ac52500…` vs `e966d652…`，均 70,279,074B）→ 同一份库的两次打包，**不能算两个独立恢复点**。
- quick_check 全部取 manifest 原值（7 个都是 `ok`），**未重跑**。

## 2. 删除取证：prod-pre102 / pre103 / pre104

| 包 | 创建时刻 | 大小 | schema / gen | PROTECTED 证据 | raw |
|---|---|---|---|---|---|
| `prod-pre102/20261208T205752-pre-1.0.2` | 2026-12-08 20:57:52 起 1387.5s（约 21:20） | 7,621,335,629B | 0043（直读 db）/ 记录 0045；gen94；nav 2026-12-07 | `production_acceptance_log.md:98`「迁移前，含 raw，**PROTECTED**」；`stage5_production_readiness.md:26`「已打 PROTECTED」 | 有 |
| `prod-pre103/20261210T115624-pre-1.0.3` | 2026-12-10 11:56:24 起 1380.2s（约 12:32） | 8,162,956,038B | 0050；gen96；nav 2026-12-09 | `production_acceptance_log.md:397`「verify ok=true、problems=[]；**touch PROTECTED**」；`audit_report.md:275` | 有 |
| `prod-pre104/20261210T140017-pre-1.0.4` | 2026-12-10 14:00:17 起 27min | 8,451,263,349B | 0055（推导）；gen96 | `stage67/build_stage67.py:22-24` `protected: True`；`audit_report.md:449` | 有 |

三包合计 **24,236,855,016B（约 24.2GB）**。

**删除窗口 2026-12-11 13:19 → 14:34:11**：起点 = `audit_report.md` §21.13「开工(13:19)」记 backups 147,654,209,129B；终点 = 宿主 `backups/` mtime `2026-12-11 14:34:11.978980000 +0800`；旁证 = `stage612/resource_ledger.json` 14:34:55 采到删后 60,861,366,973B；`stage612/cleanup_survey.py`（mtime 14:33:35）删前逐项点名这三包。

**依据**：`audit/reports/current/audit_report.md` 第 1376/1377/1378 行删除清单，理由「已被 pre-1.0.19 取代」「pre-1.0.3 保护点 schema 0050」「pre-1.0.4 保护点 schema 0055」。
**授权**：无。没有用户批准记录、没有 PROTECTED 例外说明；commit `c4dbd09`（14:56:43）是删除后 22 分钟的事后记录。
**自相矛盾**：`audit_report.md:1459` 自评「PROTECTED 全保留」，而 §21.13 删的正是 3 个 PROTECTED 包。
**违反规则**：`AGENTS.md:24`（不可逆删除须暂停请示）、`AGENTS.md:40`（禁止宿主批量删除）、`fundana/backup.py:618`、`fundana/guards.py:448`（PROTECTED 永不删）。

**不是 prune 干的**：`fundana/backup.py:605-655` 的 `prune_old` 只遍历「顶层就带 manifest.json」的目录，三包是 `prod-pre10x/<ts>-<label>/` 嵌套布局，根本不在候选集；即便在，`entries = [p for p in entries if not is_protected(p)]` 也会先摘掉 PROTECTED → **只能是宿主手工 `rm -rf`**，而全仓 grep 未留下这三条路径的删除命令。

其它痕迹：`backups/` 被 `.gitignore:23` 忽略；`git log -S prod-pre102` 只命中 `c4dbd09`/`3ceb521`（报告文本），`-S prod-pre104` 另命中 `de8573d`/`f1c7db8`；`source_test_results.json:22746` 把这三包与「无 manifest 残包」并列（归类错误，三包 manifest 完整且都做过 verify）；`C:/Users/nick/Documents` maxdepth=4 无同名目录；宿主 `$RECYCLE.BIN` 仅 180KB（rm 不经回收站）。

## 3. Docker 残留检查

| 检查 | 结果 |
|---|---|
| `docker ps -a` | 6 个：`fundana-api`/`fundana-scheduler`（均 `fundana:1.0.19`，healthy）+ 4 个无关 Exited 容器（friendly_saha/mediadiscover/md-img/md-smoke） |
| 挂载 | fundana 两容器只挂 `fundana-var`/`fundana-reports`，**无容器 bind-mount 到 `backups/` 或已删路径** |
| `docker volume ls` | 仅 `fundana-var`、`fundana-reports`；stage66 演练卷 `fundana-s66r` 已不在 → 无夹带旧库的游离卷 |
| 镜像 | 仅 `fundana:1.0.19`（e4363c43529a，232MB，14:21:45）、`fundana:1.0.18`（de1da6d1f3d9，231MB，10:42:24）；1.0.3/1.0.4/1.0.5/1.0.15/1.0.17 标签已删 |
| 容器内 | `fundana-api` 内**没有** `/backups`（compose 挂载点 `./backups:/backup` 只挂在 backup/export 类服务） |

结论：**无游离容器或卷仍指向已删路径**。

## 4. 结论：属于未经授权的 PROTECTED 删除

**是。** 三包真实存在、都打过 PROTECTED、都在 13:19–14:34 被手工删除、无任何授权记录 → **登记为真实事件（不可逆）**。

| 迁移 | 应用时刻 | 当时在场的恢复点 | 现在 |
|---|---|---|---|
| 0060_publish_revision / 0061_corporate_action | 2026-12-11T09:31:34 | pre1016-holdings（0059/PROTECTED/含 raw/09:30:45） | 在 |
| 0062_split_factor_shares | 10:14:19 | 同上 | 在 |
| 0063_fund_lifecycle | 10:27:15 | 同上 | 在 |
| 0064_coverage_evidence_and_guard | 14:22:13 | pre-1.0.19（0063/PROTECTED/含 raw/14:09:25） | 在 |

→ **0060–0063 都有回滚点，删除没有削掉它们**。

**真实影响**：
1. **0055 回滚点彻底消失**（pre104 唯一，迁移单向不可逆，现存最老 0050）。
2. **0043/0045 消失**（pre102 唯一），只剩生产卷内**未受管**副本 `/app/var/db/fundana-backup-20261208T1320.db`（7,388,958,720B，0043/gen93/nav 2026-12-07；无 reports/state/raw、无 manifest、无 sha 校验、与生产同卷 —— 正是 F-09 要避免的形态）。
3. **0050 降级**：只剩 `20261210T080503-daily`（无 state、无 raw、非 PROTECTED、valid 缺失），能起库但 reports 与 db 无法对账。
4. **台账只剩 1 行**（pre-1.0.19，schema_version/generation 均 NULL，三包从未登记）；且该行路径 `/backups/...` 在 api 容器内不可解析 → `guards.select_recovery_point(require_existing=True)` 会跳过 → **下一次 critical 迁移会 `BLOCK_RECOVERY_MISSING`**（`cmd_migrate` 只在 `BLOCK_LEDGER_UNAVAILABLE` 时才回退磁盘认领，而表存在，不会回退）。

## 5. 可回滚能力矩阵

| 包 | schema | gen | 到 0064 迁移数 | 含件 | PROTECTED | 可恢复 |
|---|---|---|---|---|---|---|
| pre-1.0.19 | 0063 | 100 | 1 | 全件 | 有 | **首选** |
| 20261211T074346-daily | 0059 | 100 | 5 | 全件 | 无 | 可（不满足 critical 的 protected 要求） |
| pre1016-holdings | 0059 | 100 | 5 | 全件 | 有 | 可 |
| 20261210T220640-pre-1.0.11 | 0058 | 97 | 6 | 全件 | 有 | 可 |
| prod-pre106 | 0058 | 96 | 6 | 全件 | 有 | 可 |
| 20261210T182952-pre-1.0.8 | 0058 | 97 | 6 | **缺 reports、缺 raw** | 有 | **不可**（restore 静默跳过缺失 tar，`fundana/backup.py:483/502/516`） |
| 20261210T080503-daily | 0050 | 96 | 14 | **缺 state、缺 raw** | 无 | **半成品** |

**恢复到 0064 的额外步骤**：① `fundana:1.0.19` + `--user 0` 跑 `backup.restore(pkg,/restore)`（Stage 6.6 教训：卷 root 属主）；② `chown -R 10001:10001 /restore/var /restore/reports`；③ **先** `migrate --backfill-ledger --backup-root /backup`（否则撞 BLOCK_RECOVERY_MISSING）；④ `migrate --apply`（pending 含 publication → risk=critical，需 24h 内含 raw 且 PROTECTED）；⑤ 起 1.0.19 验 healthz/publications/current/rankings 与 reports 指针；⑥ **立刻重打 PROTECTED 包**。

**1.0.18 与 0064 兼容性**：1.0.18 迁移清单只到 `0063_fund_lifecycle.sql`（`docker run --rm fundana:1.0.18 ls /app/fundana/migrations` 实测），镜像内无 `fundana/guards.py`，`db.ensure_schema` 仍是启动即 `migrate(conn)`。0064 已应用的库对它 pending 为空 → **可启动、读路径不受影响**（0064 只加列/建表）。但**不是合规回滚镜像**：写 publication 不填 `coverage_as_of/coverage_evidence_id/coverage_pct/coverage_qualified/coverage_basis`（F-78 失效）；对 0059/0058 恢复库会自动迁到 0063（正是 12-10 16:19 事故模式）；无 recovery_point 门禁 → **仅应急读服务，回滚后须立即以 1.0.19 重迁验收**。

## 6. 无法验证的项

1. 三包 manifest 原件已不存在 —— `created_at`/`total_bytes`/`quick_check` 只能引历史报告，无法与磁盘比对。
2. **pre104 的 0055/gen96 是部署时序推导**，非 manifest 直读，标 [存疑]。
3. **pre102 schema 两说**：`stage6/build_results64.py:325` 直读记 0043，`stage5_final_readiness.md:145` 记 0045（疑恢复后迁移态），本报告未裁决。
4. **删除命令与执行者无日志**：无 shell history、`backups/` 被 gitignore，只能定位到 13:19–14:34 窗口与「手工 rm、非 prune」的结论。
5. 删除时是否有口头同意：仓库证据无法判断（只确认无书面授权）。
6. 未重跑 quick_check、未做本轮恢复演练 —— 「可恢复」判断基于包完整性 + 代码路径 + 历史演练（Stage 6.6 的 pre103 `ok=true restore_s=477.8`），非本轮实测。

## 7. 证据索引

- `audit/reports/current/audit_report.md`：§21.13（1360–1390 删除清单）、1459（自评矛盾）、270–276（pre103）、449（pre104）
- `audit/reports/current/production_acceptance_log.md`：98（pre102 PROTECTED）、396–397（pre103 创建 + touch PROTECTED）、439（pre104）
- `audit/reports/current/findings_closure_matrix.md:120`（pre102 7,621,335,629B / 1387.5s / PROTECTED）
- `audit/reports/archive/stage5/stage5_production_readiness.md:26`、`stage5_final_readiness.md:137-145`
- `audit/2026-12-api-audit/stage67/build_stage67.py:22-24`、`stage66/restore_drill_result.json`、`stage612/resource_ledger.json`、`stage612/cleanup_survey.py`
- 本轮脚本/原始输出：`stage613/verify_backups.py`、`_verify_raw.json`、`build_inventory.py`、`enrich_inventory.py`、`_probe_prod.py`、`_probe_ledger.py`、`_probe_volcopy.py`
