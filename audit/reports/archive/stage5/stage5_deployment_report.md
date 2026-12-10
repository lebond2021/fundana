# Stage 5.1 生产部署报告（stage5_deployment_report.md）

生成时间：2026-12-08 23:45 +08:00
范围：m06012「第五阶段收尾、上线前验证与受控生产部署」的实际执行记录。
状态：**已部署**（0046–0050 迁移 + fundana:1.0.2 落地 + 首轮无 `--force` 的自动 daily 真实发布）。

本文只记实际发生的事实：命令、时刻、镜像身份、备份、迁移、容器、健康检查、真实发布结果。
未发生的自然调度窗口（21:30 之后、次日 07:30、连续三个交易日）一律在
`production_acceptance_log.md` 里标 **PENDING**，不预写成成功。

---

## 1. 部署前基线（2026-12-08 20:30–20:57，实测）

| 项目 | 值 |
| --- | --- |
| 生产 generation | 94 = `48069f312c1548bea388553e2815cfc2` / run `20261208T132728-screen-4553f3` / nav 2026-12-07 / committed 13:28:09 |
| schema | `0045_run_context_screen_link.sql`（applied 13:24:19） |
| 镜像 | `fundana:1.0.1`，image id `sha256:7e72ad867f877f841e49af8b4ad3894811ddf63777fbcbc8e35cc16dabceefc6` |
| 容器 | fundana-api（0.0.0.0:8091，healthy）、fundana-scheduler（healthy） |
| 未完成 run | 无 |
| 宿主磁盘 | C: 632G 可用（953G 总） |
| 生产卷 | /app/var 15GB（db 14G，含旧内卷备份 `fundana-backup-20261208T1320.db` 7.4GB；raw 73M；freeze 156M） |

停止写入的时间线：

1. `docker stop -t 30 fundana-scheduler` → 20:57:11 收到 SIGTERM，20:57:23 `scheduler stopped`；
2. fundana-api 保留运行（只读服务：`POST /api/v1/query` 走 read_only 连接，watchlist 增删不碰业务表）；
3. 迁移前确认无其他写入入口：宿主无 fund 计划任务、无 CLI 进程、无一次性容器在跑。

> 心跳文件里的 `updated_at` 停在 20:56:53，成为后面 D-1 的直接诱因（见 §7）。

## 2. G1：迁移前生产一致性状态包

| 项目 | 值 |
| --- | --- |
| 目录 | `C:/Users/nick/Documents/fund/fund/backups/prod-pre102/20261208T205752-pre-1.0.2` |
| 命令 | `docker run --rm --entrypoint python -v fundana-var:/app/var:ro -v fundana-reports:/app/reports:ro -v <宿主 backups>/prod-pre102:/backup fundana:1.0.2-rc7 -m fundana backup --out /backup --label pre-1.0.2 --include-raw --no-prune` |
| 耗时 | 1387.5s（23m7.5s） |
| 总字节 | 7,621,335,629 |
| DB 事实 | schema 0045 / generation 94 / publication `48069f31…` / nav 2026-12-07 / funds 9,215 / nav_rows 10,434,860 / quick_check ok |
| reports | generation 94，pointer 与 publication_state 一致（`pointer_matches_state=true`，`consistent_with_db=true`） |
| 产物 sha256 | fundana.db `bb2348bd…`（7,495,720,960B）、reports.tar.gz `eabd2255…`（51,292,708B）、raw.tar.gz `60f88f9f…`（74,302,460B） |
| 配置 | app.yaml `0ae232eb…` / source_registry.yaml `cbcf222f…` / field_policy.yaml `2d22ab3c…`；config_hash `abad5e6704bd73f61e83f1c08fb96bb0a2339076d77bd75fd1cc882292956200` |
| 卷外证明 | `out_inside_production_volume=false` |
| 校验 | `verify() ok=true problems=[]` |
| 保护 | 已写 `PROTECTED` 标记 + `pre-` 前缀 → 不参与常规 prune |
| 缺口 | manifest 的 `app.image` / `app.image_id` 为空（备份命令未传 `FUNDANA_IMAGE` 环境变量），镜像身份记录在本报告 §5 |

## 3. G2/G3/G6：用 rc11 在隔离环境完成的验证（摘要）

完整数据见 `stage5_final_readiness.md` §7.2/§7.3/§7.6/§7.7，此处只列结论：

- **G2** 恢复 + 真实 API：restore ok、startable、8 个接口全部 200（迁移后）。
- **G3** 真实 0045→0050 迁移：applied 0046–0050（约 2s），二次 migrate 返回 `[]`（幂等），quick_check ok、外键违规 0、行数不变；`verify --db` ok。
- **G6** 无 `--force` 隔离 daily（rc11，卷 fundana-g6b）：run `20261208T225110-daily-a04d8c` success，发布 **gen95 `c824ee14e2a147c6a1088e8ac04585a7`**，`publication.context_id` 非空 → F-26 修复有效。

## 4. 生产迁移（0046–0050）

| 项目 | 值 |
| --- | --- |
| 时刻 | 2026-12-08T23:00:48 +08:00 |
| 命令 | `docker run --rm --user 0 -v fundana-var:/app/var -v fundana-reports:/app/reports --entrypoint python fundana:1.0.2 -m fundana bootstrap --verify-config --migrate` |
| 应用迁移 | `0046_run_snapshot_immutable.sql`、`0047_threshold_batch.sql`、`0048_pool_gap_enrichment.sql`、`0049_pit_provenance.sql`、`0050_publication_recovery.sql` |
| 表数量 | 67 → 75 |
| 耗时 | 约 2 秒（SQL 部分；维护窗口的绝大部分花在备份与验证） |
| 迁移后 | publication 仍 gen94 committed；`verify --db` **ok=true**（files 252 / problems `[]` / counts bond_stable 36、bond_enhanced 12、bond_core 46、bond_core10 10、bond_long 20、bond_watch 107、bond_locked 12、bond_rookie 30） |
| 生产 schema 实测 | `0050_publication_recovery.sql`（`schema_migration.applied_at = 2026-12-08T23:00:48+08:00`） |

## 5. 镜像身份

| 阶段 | 镜像 | image id | LABEL |
| --- | --- | --- | --- |
| 迁移执行者 | `fundana:1.0.2`（= rc11） | `sha256:ca932c0eecec8f3dab714302ca1d9b7feff6b18d212cf6e16a9a4f73d545a3eb` | version 1.0.2-rc11 / revision stage51-rc11 |
| 首轮 daily（23:01–23:06） | 同上 | 同上 | 同上 |
| 23:39 起（最终运行态） | `fundana:1.0.2`（= rc12） | `sha256:21f3fa42f2a5de966de2cb1808af0a51720c0e9a0885a27984af7ba22e0a6bdf` | version 1.0.2-rc12 / revision stage51-rc12 |

**rc11 → rc12 的差异是被证明过的、只在一个文件里**：

- 两个镜像内 `fundana/**/*.py` 各 121 个文件，sha256 清单逐行相同 → `BUSINESS_CODE_IDENTICAL_RC11_RC12`；
- 唯一差异是 `deploy/docker/scheduler.py`（`6183a658…` → `b1656d20…`），修 D-1（长任务期间心跳停摆）；
- rc12 内 122 个文件（121 业务 + scheduler.py）与工作树 sha256 全等 → `RC12_IDENTICAL`。

因此 rc11 上完成的 G2/G3/G6 结论对 rc12 的业务代码仍然成立；rc12 需要新验证的只有调度器心跳行为，已用 3 个新回归用例 + 生产实测（§7.4）覆盖。

## 6. 容器启动与首轮真实发布

### 6.1 启动

1. `docker tag fundana:1.0.2-rc11 fundana:1.0.2`；`docker stop -t 30 fundana-api`。
2. 迁移（§4）→ `config/app.yaml` 未改；`compose.yaml` 第 20 行 `image: fundana:1.0.2`（原为 `fundana:1.0.1`）。
3. `docker compose up -d --no-build api` → fundana-api healthy（0.0.0.0:8091），`/api/v1/healthz` 200，tables 73。
4. `docker compose up -d --no-build scheduler`（23:01:37）→ 日志 `触发 21:30 窗口（现在 23:01）`，自动执行 `python -m fundana daily --quiet --source auto`。

### 6.2 首轮 daily（trigger=auto，不带 --force）

| 项目 | 值 |
| --- | --- |
| run | `20261208T230138-daily-9c738d` success，23:01:38 → 23:06:20 |
| notes | `types=bond force=False trigger=auto` |
| 耗时 | 326.6s（daily 内部 `elapsed_s` 281.6） |
| 发布 | **generation 95 = `b511f63ff9e74f729561b9dc185439fe`** |
| screen_run | `20261208T230542-screen-8d1097` / nav=metric 2026-12-08 / committed 23:06:20 |
| publication_attempt | attempt 7 = committed |
| **context_id** | `0e7bf9fc8c729c9ca404e2d7035924b6`（非空，F-26 在生产生效） |
| 统计 | universe 8,206 / base_pass 3,077 / formal 105 / locked 7 / **published 56** |
| tracker | formal 56（entered 5 / held 32 / returned 19 / exited 16） |

run_context_v2 `0e7bf9fc…`：business_date 2026-12-08、nav 2026-12-08、universe 8,228、
covered 7,487、覆盖率 **90.99%**、screening 7,487（100%）、monitor 9,215（84.23%）、
unknown_lifecycle 99、pending 1、stale 28、new_fund_backfill 45.63%、source `universe_v2`、status `linked`；
conflicts：`unknown_lifecycle_in_denominator: 99 只`（生命周期未知已计入应披露分母，需补档案）。

校验批次与证据：

| 项目 | 值 |
| --- | --- |
| validation_batch | `daily-b495ca2f5143d3dd`：17,061 行 / 8,703 只；same_day 8,273、suspected 29、undetermined 55、missing 345、stale 1；stale_snapshot_date 0；ambiguous_equal_dates 4,692 |
| 跨源抽样 | `cross_sample-6e223a03833c536e`：1,415 行 / 12 只 / mismatch 1 |
| nav 当日 | 2026-12-08 共 7,762 行 |
| 指标日表 | fund_metric_daily as_of 2026-12-08 共 24,264 行 |
| 阈值 | screen_threshold 42 条 |
| 缺口队列 | 2,098（historical_gap 1,486 / missing_on_as_of 473 / never_nav 139），gave_up 0 |
| raw | origin `original` 91,440 / `refetch` 13 |
| 日更锁 | `daily_lock` fence 1，owner `…:82cc67fa`，23:07:04 释放（未残留） |

门禁（`validated.json`）：status **warning**、blocks `[]`；warnings 为
`enhanced_empty`、`forward_not_ready`、`valuation_unavailable`、`stale_publication`、
`board_drift`、`board_turnover`、`dsr_skill`（均为既有已知项，非本轮新增）。

## 7. 部署中发现的问题与处置

### 7.1 D-1：长任务期间心跳停摆 → `/api/v1/health/daily` 503

**现象**：部署后 23:09 探测，8 个接口里只有 `/api/v1/health/daily` 返回 **503**，
唯一 fail 项：`scheduler: 调度器心跳已 133 分钟未更新`（`age_seconds` 7,983）。

**根因**：`deploy/docker/scheduler.py` 只在主循环迭代末尾写心跳；主循环是单线程，
`subprocess.run` 跑 daily（326s）和卷外备份（22m4s）期间完全阻塞。
旧心跳停在停机前的 20:56:53，新容器 23:01:37 起来后先跑了 5 分半 daily，
再跑 22 分钟备份，两段合计远超 `ops.heartbeat_max_age_s=900`。

**影响**：不是发布失败（gen95 已 committed），但监控不可用——每天日更+备份窗口内
`/api/v1/health/daily` 与容器 healthcheck 同时判死，运维分不清「正在备份」和「调度器挂了」。

**修复（rc12）**：新增 `run_with_beat(job, beat_fn, interval=POLL_SECONDS)`，
在子进程运行期间起守护线程每 30 秒推进心跳（`beat(light=True)`，不查库，避免与
daily 抢写），任务结束（含异常）立刻停线程并 join。daily 与两种备份调用都包起来。

**验证**：

- 3 个新回归用例（心跳在长任务中推进 / 任务异常不泄漏线程 / 心跳真实落盘），
  `tests.test_docker_scheduler` 24 项 OK；rc12 镜像内全套 **1,047 项收集 / 12 跳过 / 1,035 通过**。
- 生产实测：23:39:15 起两个容器同时切到 rc12；`/api/v1/health/daily` 由 **503 fail** 变为
  **200 warn**，scheduler 块 `ok 调度器心跳 7s 前`；`docker ps` 两个容器均 healthy。
- 真实长任务窗口的一次实拍要等到次日 07:30 的自动 daily（`production_acceptance_log.md` 记 PENDING）。

### 7.2 备份产物重新整体哈希，真规模多花约 12 分钟

`backup.create()` 在 sqlite 在线副本落盘后立刻对整份 7.6GB 文件算 sha256（`fund/fundana/backup.py:166-167`），
在宿主 bind mount（≈6MB/s 有效读）上等于又多花 12–13 分钟；这就解释了为什么一次
daily 备份要 22 分钟。功能正确（`verify()` 依赖这份 sha），但可以改成写时增量哈希。
记为 **F-29（性能，非阻断）**，不阻塞上线。

### 7.3 日常备份不含 raw（策略，已明确记录）

调度器的自动备份命令是 `python -m fundana backup --out /backup --label daily`，
**没有** `--include-raw`：`raw.tar.gz` 只出现在迁移前状态包里（G1 包 74,302,460B）。
这意味着「日常」备份不覆盖原始响应对象，raw 的证据保全靠
①迁移前状态包 ②`fundana audit raw` 巡检 + `origin='refetch'` 重取（本轮 `refetch` 13 条）。
如需每天带上 raw，只需给 `deploy/docker/scheduler.py` 的备份 argv 加 `--include-raw`（约 +74MB、+1–2 分钟）。
当前按「不扩范围」原则未改，作为待用户决定的策略项。

## 8. 自动备份（部署后第一份真实周期备份）

| 项目 | 值 |
| --- | --- |
| 触发 | daily exit=0 后由调度器自动触发（`backup start` 23:07:04） |
| 完成 | 23:29:08，`backup exit=0` |
| 耗时 | 1323.9s（22m4s） |
| 目录 | `C:/Users/nick/Documents/fund/fund/backups/20261208T230705-daily` |
| 总字节 | 7,661,597,335 |
| DB | schema 0050 / **generation 95** / publication `b511f63f…` / nav 2026-12-08 / funds 9,215 / nav_rows 10,442,622 / quick_check ok |
| reports | generation 95，`pointer_matches_state=true`、`consistent_with_db=true` |
| 产物 | fundana.db `b8a6ae05…`（7,607,840,768B）、reports.tar.gz `485f4b96…`（53,737,066B）、config 三件套（sha 与 G1 包一致） |
| 卷外 | `out_inside_production_volume=false` |
| 复验 | `backup.verify()` → `ok=true problems=[]`（逐文件 size+sha256 + quick_check + generation 对账） |
| 保留 | keep_daily 7 / keep_weekly 4；G1 包为 `pre-` 前缀 + PROTECTED，不参与 prune |

## 9. 部署后生产验收（截至 2026-12-08 23:45）

| 验收项 | 实测值 |
| --- | --- |
| API 镜像 | fundana:1.0.2 = `sha256:21f3fa42f2a5de966de2cb1808af0a51720c0e9a0885a27984af7ba22e0a6bdf`（LABEL 1.0.2-rc12），healthy |
| scheduler 镜像 | 同上，healthy |
| schema | `0050_publication_recovery.sql` |
| config_hash | `abad5e6704bd73f61e83f1c08fb96bb0a2339076d77bd75fd1cc882292956200`（与 G1 包一致，配置未变） |
| 旧版历史发布可读性 | gen94（无 context_id，属旧口径）仍可读，`/api/v1/publications/current` 正常返回 gen95 |
| 新版上下文/批次关联 | run_context_v2 `0e7bf9fc…` ↔ screen_run `8d1097` ↔ publication gen95 context_id 三方同值 |
| 覆盖率 | 应披露池 8,228 / 覆盖 7,487 = **90.99%**（screening 池 7,487 = 100%） |
| 缺口与回补 | 队列 2,098 条，gave_up 0；本轮 collect 阶段已尝试回补 |
| 跨源 | 近 7 天可比 1,440 条 / 61 个业务日 / 不一致率 0.00%（`require_cross_source=false`，仍为 warn 级） |
| 阈值可用性 | 冻结 42 条（7 条必要阈值齐备，否则会记录 `freeze_skipped`） |
| 原始证据巡检 | `raw_evidence`：缺失 488、recovered 12、refetch 失败 8（warn，非 fail） |
| 自动备份 | 已跑 1 次并 verify 通过（§8） |
| publication/revision/pointer/state | `verify --db` ok=true，252 个文件与 manifest 一致 |
| 健康总览 | `/api/v1/health/daily` **200 warn**（仅 gap 2,098 与 raw 488 两条 warn） |

其余 7 个接口（healthz / publications/current / publications/summary / rankings / universe/coverage /
search / schema）均为 200。

## 10. 停止条件与回滚（未触发）

部署全程未触发停止条件。已就位的回退路径（§九 演练结论）：

- 可靠回退 = **恢复 G1 状态包**（不是「把镜像换回 1.0.1 继续跑」）；
- 1.0.1 在 0050 库上实测：只读接口全 200，`daily --force` 会成功发布但产出的
  publication `context_id` 为 NULL、nav_cross_check 无 batch_id → 再升级时被
  `validation_context / validation_batch / validation_hard_block` 拦死；
- 恢复后必须 `chown -R 10001:10001 <target>/var <target>/reports`，否则首次发布报
  `Permission denied: '/app/reports/runs/...'`（演练中真实踩到）。

## 11. 未完成 / 未验证（不写成已验收）

1. **21:30 自然窗口**：本日 21:30 的调度在部署前是 skipped/失败链（12-08 07:30 失败、13:24 手工 `--force`）；
   部署后首轮是 23:01 的补跑（`trigger=auto`），**不是**21:30 的自然窗口。
2. **次日 07:30 与连续三个交易日**：PENDING，见 `production_acceptance_log.md`。
3. **rc12 长任务心跳实拍**：PENDING（等 07:30 那轮 daily+备份期间观察心跳是否持续刷新）。
4. **外置磁盘/NAS 复制**：未配置（用户已明确「暂不擅自决定目标」）。
5. **日常备份是否纳入 raw**（§7.3）：策略待定。
6. **prune 保留策略的真实删减**：未在生产验证（当前只有 G1 包 + 1 份 daily 备份，未到触发阈值）。

## 12. 附：本次实际执行的命令清单

```bash
# 1) 停写入
docker stop -t 30 fundana-scheduler
docker stop -t 30 fundana-api

# 2) 迁移前状态包（含 raw，保护标记）
docker run --rm --entrypoint python \
  -v fundana-var:/app/var:ro -v fundana-reports:/app/reports:ro \
  -v C:/Users/nick/Documents/fund/fund/backups/prod-pre102:/backup \
  fundana:1.0.2-rc7 -m fundana backup --out /backup --label pre-1.0.2 --include-raw --no-prune

# 3) 迁移（新镜像执行）
docker run --rm --user 0 -v fundana-var:/app/var -v fundana-reports:/app/reports \
  --entrypoint python fundana:1.0.2 -m fundana bootstrap --verify-config --migrate

# 4) 迁移后联合校验
docker run --rm -v fundana-reports:/app/reports -v fundana-var:/app/var:ro \
  --entrypoint python fundana:1.0.2 -m fundana verify --db

# 5) 起 API → 健康 → 起 scheduler（触发补跑）
docker compose up -d --no-build api
docker compose up -d --no-build scheduler

# 6) D-1 修复后的最终运行态
docker tag fundana:1.0.2-rc12 fundana:1.0.2
docker compose up -d --no-build api scheduler
```
## 13. 最终运行态（rc13）与部署后清理（2026-12-08 23:55 追加）

第 6 步命令当时用的是 rc12；最终运行态已升级为 rc13（`ops_health.py` 两条告警），实际命令：

```bash
docker build -t fundana:1.0.2-rc13 --build-arg GIT_SHA=stage51-rc13 \
  --build-arg BUILD_VERSION=1.0.2-rc13 --build-arg BUILD_DATE=2026-12-08T23:55:00+08:00 \
  -f deploy/docker/Dockerfile .
# 身份核对：122 个文件（121 fundana py + deploy/docker/scheduler.py）与工作树 sha256 全等 → RC13_IDENTICAL
# 镜像内全量回归：1,049 收集 / 12 跳过 / 1,037 通过（300.355s）
docker tag fundana:1.0.2-rc13 fundana:1.0.2
docker compose up -d --no-build api scheduler
```

rc13 上线后实测：

| 项 | 值 |
| --- | --- |
| 容器镜像 | `fundana-api` / `fundana-scheduler` 均 `sha256:83446bf28205a9e4b3b049285a529dded083e3cc810eecaed0ebf967be041821`，healthy，RestartCount 0 |
| 调度器 | `scheduler up ... next run at 2026-12-09 07:30:00`（未重复补跑 21:30 窗口） |
| 接口 | healthz / health/daily / funds/000003 / rankings / publications/current / report/current / research/shadow_rank / universe/coverage / operations/status / api-health **全部 200** |
| health/daily | **200 warn**：run ok / nav ok（有效净值日 2026-12-08，池 8,228 覆盖 90.99%）/ publish ok（23:06:20 发布，门禁 warning 已记录）/ scheduler ok（心跳 1s）/ gap warn（2,098）/ cross_source ok（近 7 天 1,440 条 / 61 业务日 / 0.00%）/ raw_evidence warn（488 缺失，已重取 12 / 失败 8） |
| 两条新告警 | 均未触发（净值 lag 0 天、发布 0 天），阈值 5 天，判据已由单测覆盖 |

**部署后清理**（避免遗留旧版写入入口，m06012 §八 第 11 步）：

- 删除隔离验证用的两个 API 容器：`fundana-g6-api`（`1.0.2-rc10`）、`fundana-rb-api`（`1.0.1`，回滚演练用）→ 现在运行的 fund 容器只剩 api 与 scheduler，无旧版在线写入者。
- 删除 13 个演练卷（drill / drill2 / g6 / g6b / rb / replay-var / replay-reports / restore / restore2 / restore-var / restore-reports / reports93 / verify）→ Docker 本地卷占用 145.6GB → 41.9GB。
- 删除 rc1–rc10、rc12 镜像标签（rc12 已被 rc13 取代）→ 镜像占用 5.98GB → 5.42GB。**保留** `fundana:1.0.1`（回滚参考 + §九 已验证其在新库上的真实后果）、`fundana:1.0.2-rc11`（隔离验收镜像）、`fundana:1.0.0`（历史，不作常规回滚目标）、`fundana:replay`、`fundana:1.0.2`。
- 宿主备份目录**未删**：`backups/prod-pre102`（迁移前 PROTECTED）、`backups/20261208T230705-daily`（生产首轮自动备份）、`backups/drill`、`backups/20261208T165237-drill-consistent2`（演练证据）。是否清理演练产物留给用户决定（合计约 14GB）。

