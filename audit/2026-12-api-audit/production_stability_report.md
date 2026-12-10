# 生产稳定性验收报告（第四阶段）

- 验收时间：2026-12-08 13:53 – 14:20（Asia/Shanghai）
- 生产版本：`fundana:1.0.1`（image id `7e72ad867f87`，digest 同 id，构建 13:41）
- 验收方式：只读生产取证 + 隔离库/隔离卷演练；未改业务代码、未改生产数据、未重启容器
- 证据目录：`fund/audit/2026-12-api-audit/stage4/`（`immutability_probe.out`、`coverage_q.out`、`gap_queue_probe.out`、`guard_matrix_probe.out`、`skip_evidence.out`、`threshold_notes.md`、`cross_notes.md`、`rollback_notes.md`）

## 1. 版本与镜像一致性（不是看标签，是看内容）

| 检查项 | 实测结果 | 判定 |
|---|---|---|
| api 容器镜像 | `sha256:7e72ad867f87…`，Config.Image=`fundana:1.0.1` | 与标签一致 |
| scheduler 容器镜像 | 同上（同一 image id） | 一致 |
| 容器启动时间 | 2026-12-08T05:42Z（13:42 本地），Restarts=0 | 一致 |
| 镜像内代码 vs 工作树 | 115 个 `fundana/**/*.py` 逐文件 sha256，`tr -d '\r'` 后 diff **0 行差异** | **一致** |
| 镜像内 .git | `/app` 下无 .git | 无法从镜像取 commit |
| 镜像 labels | `docker image inspect --format '{{.Config.Labels}}'` → `map has no entry for key "Labels"` | **无构建元数据** |
| 代码版本 | `config.load_config()['code_version']` = `0.1.0` | 与 config 一致 |
| 配置指纹 | `config_hash = abad5e6704bd73f61e83f1c08fb96bb0a2339076d77bd75fd1cc882292956200` | 已记录，可用于后续比对 |
| 同名标签多内容 | `fundana:1.0.1` 仅指向 7e72ad867f87；`1.0.0`=db1306397dbd、`replay`=c8f5abcf1977 | 无歧义 |
| T20 修复在镜像内 | `fundana/ops_health.py` 源码含 `run_context` | 在 |
| T21 修复在镜像内 | `deploy/docker/scheduler.py` 中 `latest_daily_success_epoch`、`effective_last_exit` 各 2 处命中 | 在 |

> 结论：两个容器跑的就是当前工作树代码，T20/T21 均在。**缺口**：镜像无 labels、无 .git，无法从镜像本身证明 commit；目前只能靠「115 文件哈希全等」这一条强证据链。

## 2. 数据库与迁移状态

| 检查项 | 实测 |
|---|---|
| schema 版本 | `0045_run_context_screen_link.sql`（前两位 0044 / 0043） |
| `PRAGMA quick_check` | `ok` |
| `PRAGMA journal_mode` | `wal`；`fundana.db-wal` = **0 字节**（无 WAL 膨胀） |
| 库体积 | 7,148.5 MB（`page_count*page_size`）；`/app/var/db` 目录 14 GB |
| `/app/var` 总量 | 15 GB（db 14G、freeze 156M、raw 73M、logs/state 各 20K） |
| 目录内另有 | `fundana-backup-20261208T1320.db` 7,388,958,720 B（同卷备份，见回滚报告） |

## 3. 发布链一致性

| 对象 | 值 |
|---|---|
| 当前指针 | `/app/reports/.publication_current → runs/20261208T132728-screen-4553f3/revisions/48069f312c1548bea388553e2815cfc2`（symlink，属主 10001） |
| 当前 publication | generation **94**，`publication_id=48069f312c1548bea388553e2815cfc2`，run `20261208T132728-screen-4553f3`，`nav_as_of=metric_as_of=2026-12-07`，committed 13:28:09 |
| 上两代 | 93 `63ca7dd6…` / run `20261204T213226-screen-238bb0` / nav 12-04；92 nav 12-03 |
| publication_attempt | 6 行全部 `committed`（gen 89–94）；attempt 6：13:27:42 → 13:28:09 |
| screen_run（最新） | `20261208T132728-screen-4553f3`：business_date 2026-12-08、nav 12-07、universe 8078、base 3075、formal 160、locked 12、published 48、status done |
| screen_run（上一轮） | `20261208T073224-screen-75f289`：nav 12-04、base 0、formal 0（失败轮留痕） |
| run_context | **仅 1 行**：business_date 2026-12-07、run `20261208T132458-daily-d710f9`、screen_run `20261208T132728-screen-4553f3`、nav=metric=12-07、universe 8089、covered 7494、92.64%、hash `30dc82c4…`、source `universe_scope_v1` |
| universe_scope | 9,215 行，但**只有 1 个 business_date** |
| 门禁记录 | `publication_gate` status=warning，blocks=[]，warnings=[`forward_not_ready`,`valuation_unavailable`,`dsr_skill`] |

门禁关键 check（原文）：`source_incomplete pass` / `risk_unready pass（365 天覆盖 48/48）` / `no_formal_members pass（48 只）` / `artifact_mismatch pass（248 个产物与 manifest 一致）` / `stale_publication pass（有效净值日 2026-12-07，池内覆盖 92.64%）` / `board_turnover pass（15.4%）` / `board_drift pass（6.2%）`。

**但**：`validation_hard_block pass` 的原文是「同源同日可比 **24 行**，不一致 0.00%；同日对齐 **0 只（0.0%）**」，而同日 12-08 实际写入 `nav_cross_check` **17,062 行**（pass 13,356 / soft 3,136 / mismatch 2 / date_shift 80 / stale 1 / undetermined 58）。门禁看的是 `screen_run.nav_as_of`=12-07 的 24 行，不是本轮 12-08 的 17,062 行 —— 详见 `data_quality_validation.md` §5 与 `remaining_findings.md` F-01。

## 4. 健康检查真实性

`GET /api/v1/healthz` → `{"ok":true,"data":{"status":"ok","tables":65,...}}`（只证明进程与库可读，不证明数据）。

`GET /api/v1/health/daily`（14:12:13）→ `status=ok`，五项：

| 项 | 状态 | 关键内容 |
|---|---|---|
| run | ok | 最近 success：`20261208T132728-screen-4553f3`，age 0.74h，无 running、无 stale、7 日 abandoned 0 |
| nav | ok | `effective_date=2026-12-07`、`source=run_context`、池 8089、覆盖 92.64%、lag 0 天 |
| publish | ok | gen 94 committed，gate status=warning（已记录） |
| scheduler | ok | 心跳 22s 前；slots [07:30,21:30]；next 2026-12-08T21:30；last_run 07:32:30 exit=0 |
| gap | ok | open 0、resolved_7d 0 |

**同一响应里自相矛盾的一处（重要）**：`nav.recomputed` = `{effective_date: 2026-12-04, effective_coverage_pct: 94.17, universe: 8770}`。即：按「全活跃基金 8,770 只、90% 门槛」重算，12-07 只有 **88.52%**，够不上有效日；而 run_context 用**池口径 8,089 只**算出 92.64%，据此发布 12-07。健康端点直接采信 run_context（T20 的改动），**不把两口径冲突升级为告警**。

> 判定：健康端点「不撒谎但也不报警」。它真实反映了发布时使用的口径，却掩盖了「按旧口径 12-07 尚未有效」这一事实。这是 12-07 21:30 跳过、12-08 13:24 需要 `--force` 才发出的直接原因（见 §5）。

## 5. 真实调度记录与跳过归因（直接证据 / 推断 分开）

| 时间 | 状态 | 证据 | 归因性质 |
|---|---|---|---|
| 12-05 07:30 | skipped | snapshot `nav_date=2026-12-04`、showday [12-04, 12-03]、written 7979/universe 8240、stages=6 | **直接**：上游未给新净值日 |
| 12-05 21:30 | skipped | nav_date=12-04、written 8255/8749 | **直接** |
| 12-06 07:30 | skipped | nav_date=12-04、written 8255/8749 | **直接** |
| 12-06 21:30 | skipped | nav_date=12-04、written 8256/8754 | **直接** |
| 12-07 07:30 | skipped | nav_date=12-04、written 8257/8754 | **直接** |
| 12-07 21:30 | skipped | nav_date=**2026-12-07**、written **7634**/8754 = **87.2%** | **推断**（旧代码不记 skip detail）：覆盖率未达 90% 有效日门槛 |
| 12-08 07:30 | **failed** | notes=`publish_guard_precheck`；stage 14 detail=`as_of_mismatch: screen_run nav_as_of=2026-12-04 != as_of=2026-12-07`；screen stage universe 8759 / formal 0 | **直接**：双口径 as_of 漂移（P0-01 修复前的老 bug） |
| 12-08 13:24:58 | success | `daily --types bond --force`，24 阶段（含 run_context），191.3s，gen 94 | 人工补跑 |

结论：
1. 12-05/06 及 12-07 早间的跳过**有直接证据**（上游 showday 仍停在 12-04），属正常节假日/未披露跳过。
2. 12-07 晚间跳过**只能推断**（87.2% < 90%），但推断与 health 的 `recomputed=2026-12-04/94.17%` 互相印证，可信。
3. 12-08 早间失败是**真实缺陷**（不是数据问题），已由 1.0.1 的 run_context 一次性冻结修掉；同一轮之后未再复现。
4. 12-08 的成功**依赖 `--force`**。按本阶段原则「不得把人工补跑成功等同于自动调度成功」，因此**自动调度尚未通过验收**。

## 6. 重启恢复与并发隔离

- T21 实测：07:30 轮真实 exit=1，13:24 手工轮成功更晚 → 心跳 `last_exit` 被成功轮清 0（`effective_last_exit` 生效），scheduler 重启（13:42）后**没有**重复补跑 07:30（`due_slot` 用 `last_run_at >= 今日窗口` 判定）。→ **重启恢复行为正确**。
- 反向风险：因为「手工成功」也会清 `last_exit`，**调度器无法区分「自动成功」与「人工成功」**。若人工补跑长期替代自动调度，心跳会一直显示绿。
- 并发：`daily.run()` 只做 `db.start_run` + `ops_health.reap`（心跳>45min 的僵尸回收），**没有互斥锁，也没有「已有 daily 在跑」检测**；`db.py` 只有 15s busy_timeout。手工 daily 与调度器 daily 可以真正并发，叠加 `run_context` 的 UPDATE 语义会写出混搭上下文（见 `run_context_integrity_report.md` S6）。

## 7. 五层健康评分

| 层 | 状态 | 依据 |
|---|---|---|
| 进程健康 | 绿 | 两容器 healthy、Restarts=0、healthz 200 |
| 调度健康 | **黄** | 心跳正常、next_run 正确、重启不重跑；但无法区分人工/自动成功，且无并发保护 |
| 任务健康 | **黄** | 12-08 07:30 真实失败一次；12-08 13:24 靠 `--force` 才成功；21:30 尚未到达 |
| 数据健康 | **黄** | 池内覆盖 92.64%，但全活跃口径 88.52%；同日 17,062 行校验未进门禁；236 只新基金将被永久排除 |
| 发布健康 | 绿（有条件） | gen 94 committed、指针一致、248 产物与 manifest 一致、guard 三方比对通过；但门禁的校验维度实际只覆盖 24 行 |

## 8. 连续交易日验收（PENDING）

| 窗口 | 状态 | 说明 |
|---|---|---|
| 2026-12-08 21:30 | **PENDING** | 验收时（14:20）未到达 |
| 2026-12-09 07:30 | **PENDING** | 需真实证据 |
| 2026-12-09 21:30 | **PENDING** | 需真实证据 |
| 三个连续交易日的自动发布 | **PENDING** | 至少需 12-09、12-10、12-11 三个交易日的真实运行记录 |

判定规则（供后续复核）：每轮须有 `run` 表记录 + 心跳 `last_slot/last_exit` 对齐 + 成功轮有 `run_context` 与 `controlled_skip`（或 24 阶段全 ok）；合法跳过必须能从 `controlled_skip.notes` 直接读出原因，不接受「看日志猜」。

## 9. 未完成 / 无法验证项

| 项 | 标记 | 原因 |
|---|---|---|
| 21:30 及次日 07:30 自动调度 | PENDING | 时间未到 |
| 三个连续交易日 | PENDING | 时间未到 |
| 新基金纳入后的完整采集/筛选/发布 | PENDING | 下一次业务日 12-09 才会发生 |
| 数据源延迟下的 controlled_skip 真实样本 | PENDING | 12-08 之后才会产生带 `controlled_skip` 的跳过 |
| Docker 重启后任务恢复 | UNVERIFIED | 未重启生产（会打断验收窗口）；只验证了 scheduler 进程重启（13:42）后的行为 |
| 无人登录场景（Docker Desktop 引擎） | BLOCKED | 引擎随用户登录启动；真正无人登录需 Windows 服务或 WSL2 systemd，属部署形态决策 |
| 镜像 commit 级溯源 | UNVERIFIED | 镜像无 labels、无 .git，只能靠 115 文件哈希 |
