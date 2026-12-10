# 第五阶段生产就绪与上线方案（stage5_production_readiness）

**最终状态（2026-12-08 22:55 修订）**：候选版本 = `fundana:1.0.2-rc11`（`sha256:ca932c0eecec8f3dab714302ca1d9b7feff6b18d212cf6e16a9a4f73d545a3eb`），schema 目标 `0050`，上线结论 **GO**（G1–G7 全部通过，见 `stage5_final_readiness.md`）。
**历史状态（2026-12-08 17:35 首版）**：候选版本 rc5（`sha256:6929822e…`），结论 CONDITIONAL GO，6 个前置条件待满足。该版本已被 rc11 取代，本文件正文已按最终状态重写；首版的 C1–C6 全部在 Stage 5.1 内关闭（关闭证据见 §1.1）。
当前生产：镜像 `fundana:1.0.1`（`sha256:7e72ad86…`）、schema `0045`、generation 94、`fundana-scheduler` 已于 20:57:23 停止，`fundana-api` 保留只读服务。
**本阶段截至本文件生成时未执行任何生产迁移/镜像切换。**

> **部署后更新（2026-12-08 23:55，实测）**：本文件正文是 22:55 的上线前方案，现已按 §8 执行完毕，历史状态保留如下。
> - 23:00:48 生产迁移到 `0050_publication_recovery.sql`（表 67→75，`verify --db` ok）。
> - 23:01 首轮 `trigger=auto` daily 成功（326.6s，无 `--force`，gen95 `b511f63f…`、context_id 非空）。
> - 23:39 切 rc12（修 D-1 心跳停摆）；23:49 切 rc13（两条告警）。当前生产镜像 `fundana:1.0.2` = `sha256:83446bf28205a9e4b3b049285a529dded083e3cc810eecaed0ebf967be041821`。
> - 生产首轮自动备份 23:07 触发、22m4s、7,661,597,335B、`verify ok`、reports 与库同 gen95。
> - `/api/v1/health/daily` = **200 warn**（warn 仅 gap 2,098 与 raw_evidence 488）。
> - §7 未验证项状态：自然调度 21:30 / 次日 07:30 / 连续三个交易日仍 **PENDING**（时间未到）；生产自动备份已由 23:07 那轮关闭；无人登录仍 **BLOCKED/DEFERRED**。
> - 部署发现的 F-28（心跳停摆）已修（rc12）；F-29（备份重复哈希）记 OPEN 性能项。
> 详见 `stage5_deployment_report.md`、`production_acceptance_log.md`、`findings_closure_matrix.md` 的部署后三态表。

## 1. 上线结论：GO

代码、隔离验证、真实生产副本验证全部通过：宿主 1,044 项回归（11 跳过）全 OK、最终镜像内 1,044 项（12 跳过）全 OK、真实 0045→0050 迁移 2.06s 幂等、G1 生产状态包 23m7.5s 并 verify 通过、隔离 daily 不带 `--force` 端到端发布成功（gen 95）。

### 1.1 首版 6 个前置条件的关闭情况

| # | 首版条件 | 最终状态 |
| --- | --- | --- |
| C1 | 迁移前卷外一致性备份 + verify（`reports.consistent_with_db=true`） | **已关闭**：`backups/prod-pre102/20261208T205752-pre-1.0.2`，7,621,335,629B，1387.5s，`verify ok=true problems=[]`，reports 与库同为 gen 94，已打 `PROTECTED` |
| C2 | 迁移期间停 scheduler | **已关闭**：20:57:23 停止；迁移在隔离卷完成，生产迁移按 §2 执行 |
| C3 | 首轮 daily 不带 `--force` | **已关闭（隔离）**：rc10 在真实生产副本上 250.3s 发布 gen 95，`force=False trigger=manual`；rc11 复验见 `stage5_final_readiness.md` §7.7 |
| C4 | generation 94 处置 | **已决定**：保持现状、不重发（用户 m06012 明确"不批准强制重发"）；归因错误已纠正（`stage5_migration_validation.md` §8.1） |
| C5 | 备份位置与保留策略 | **已决定**：宿主 `fund/backups` 为当前卷外位置，每日 7 / 每周 4，迁移前备份单独保护不参与 prune；外置目标待定 |
| C6 | 备份须读写挂载 `/app/var` | **已关闭**：G1 实际用读写挂载；`backup.py` 另加只读回退（`mode=ro` URI）以兼容只读场景 |

## 2. 部署步骤（最终版，按 m06012 §八 顺序）

与首版的关键差异：**先锁定镜像，再用该镜像执行迁移**，不允许旧镜像跑迁移；且 §八 要求把"确认无旧版写入任务"作为迁移后的显式检查。

### 2.1 锁定镜像身份

```bash
docker image inspect fundana:1.0.2-rc11 --format '{{.Id}} {{index .Config.Labels "org.opencontainers.image.version"}}'
# 期望：sha256:ca932c0eecec8f3dab714302ca1d9b7feff6b18d212cf6e16a9a4f73d545a3eb 1.0.2-rc11
docker tag fundana:1.0.2-rc11 fundana:1.0.2      # 正式标签与已验证候选同一 image id
```

### 2.2 记录配置与挂载

- config hash：`abad5e6704bd73f61e83f1c08fb96bb0a2339076d77bd75fd1cc882292956200`
- 挂载：`fundana-var:/app/var`、`fundana-reports:/app/reports`、`./backups:/backup`（scheduler）
- compose.yaml:20 `image: fundana:1.0.1` → `fundana:1.0.2`

### 2.3 停写入入口

```bash
docker stop -t 30 fundana-scheduler    # 已在 20:57:23 执行
docker ps --format '{{.Names}} {{.Image}}'   # 确认无 1.0.1 的一次性容器在跑
docker stop fundana-api                # 迁移前停 api（避免 watchlist 写与迁移并发）
```

### 2.4 用新镜像执行生产迁移

```bash
docker run --rm --user 0 \
  -v fundana-var:/app/var -v fundana-reports:/app/reports \
  --entrypoint python fundana:1.0.2 -c "import sys; from fundana.cli import main; sys.argv=['fundana','bootstrap','--verify-config','--migrate']; main()"
```

预期：应用 `0046/0047/0048/0049/0050`，耗时约 2 s（隔离库实测 2.06s）；再跑一次返回 `applied=[]`。

### 2.5 确认 schema 与三方一致

```bash
docker run --rm --user 0 -v fundana-var:/app/var -v fundana-reports:/app/reports \
  --entrypoint python fundana:1.0.2 -c "import sqlite3;c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True);print(c.execute('select version from schema_migration order by applied_at desc limit 1').fetchone())"
# 期望 ('0050_publication_recovery.sql',)
docker run --rm --user 0 -v fundana-var:/app/var -v fundana-reports:/app/reports \
  --entrypoint python fundana:1.0.2 -m fundana verify --db
# 期望 ok=true，problems=[]
```

### 2.6 起新版服务

```bash
docker compose up -d --no-build api
docker compose ps        # 期望 fundana-api healthy，image = fundana:1.0.2
curl -s localhost:8091/api/v1/healthz
curl -s localhost:8091/api/v1/publications/current
docker ps --format '{{.Names}} {{.Image}}'   # 确认没有 1.0.1 容器残留
```

### 2.7 首轮 daily（不带 `--force`）

```bash
docker compose --profile jobs run --rm --no-deps daily    # 或直接起 scheduler 等窗口
```

通过标准：`status=success` 且发布新 generation，或 `controlled_skip` 且 notes 带可解释 reason；stages 含 `nav_gap_discover`/`raw_evidence`/`validation_batch`；`publication.context_id` 非空。

### 2.8 起 scheduler 并观察

```bash
docker compose up -d --no-build scheduler
cat <<'EOF'  # 心跳
docker exec fundana-scheduler cat /app/var/state/scheduler-heartbeat.json
EOF
```

## 3. 首轮验收观察点

| 检查 | 命令 | 通过标准 |
| --- | --- | --- |
| 健康 | `curl -s localhost:8091/api/v1/healthz` | `ok=true`，`tables=75` |
| 日更健康 | `curl -s localhost:8091/api/v1/health/daily` | 五项 ok（或带可解释 warn） |
| 发布三方一致 | `verify --db` | `files.ok=true && db.ok=true` |
| 上下文关联 | `select context_id from publication order by generation desc limit 1` | 非空（F-26） |
| 批次证据 | `validation_batch` 当日行 | `status=completed`、`rows>0`、`stale_snapshot_date=0` |
| 三池口径 | `run_context_v2` | `pools_json`、`unknown_lifecycle` 单列、`conflicts` 可读 |
| 互斥 | 再起一次 daily | 第二次 `locked_out`，不建新 run 行 |
| 调度心跳 | `scheduler-heartbeat.json` | `slots` 07:30/21:30、`last_backup_at` 出现 |
| 备份 | `ls backups/` | 出现 `<ts>-periodic` 或 `-daily` 目录，`verify` 通过 |

## 4. 回滚方案（已实测，非推断）

| 场景 | 手段 | 实测结论 |
| --- | --- | --- |
| 迁移后想回退镜像 | **不允许**直接回 1.0.1 继续生产 | 1.0.1 在 0050 上能读能写，但写出的 publication `context_id=NULL`、`screen_run.context_id=''`、不写 `run_context_v2`、`nav_cross_check.batch_id` 全 NULL；随后用新镜像 `publish --allow-republish` 该 run 会 `PublicationBlocked: validation_context, validation_batch, validation_hard_block` |
| 数据被写坏 / 需要完整回退 | 用 G1 状态包 `restore` 到新卷 → 校验 → 切卷 | restore 817.6s、db_copy 765.0s、reports 4.1s、7,860 文件、startable=true、recovery_point gen 94 / nav 12-07 / schema 0045 |
| 服务恢复时间 | 约 **15 分钟**（restore + 启动；不含重新采集） | 同上 |
| 发布结果错误但库正常 | `republish --run-id <旧> --dry-run` 先看差异，再正式向前重发 | `publication_recovery` 落审计；`_diff_history` 拒绝对旧行的删除/改写 |
| 指针/state 错位 | `verify --db` 定位 | 不允许直接改指针或改 generation 号 |

**数据损失范围**（若走状态包恢复）：部署后新采集的净值与新一轮发布。可从数据源重采 + 重跑 daily 重建，最多 1 个交易日窗口。
**禁止**：删 publication 历史行、改旧 generation 编号、只改符号链接当回滚、用旧镜像在新库上继续发布、未经新版门禁重发历史运行。

## 5. 风险登记（最终版）

| # | 风险 | 影响 | 缓解 |
| --- | --- | --- | --- |
| R1 | 首轮 daily `controlled_skip`（无新有效净值日） | 无新 generation | 允许；验收看 notes 的 reason（`no_new_effective_date`/`metric_below_threshold`），不看 generation |
| R2 | `pit_provenance` 拦历史日 recomputed 发布 | 历史补发被拦 | 有意为之；确需补发先补 `fund_metric_snapshot` |
| R3 | 备份占 IO 与 21:30 轮重叠 | 日更变慢 | `FUNDANA_BACKUP_MIN_INTERVAL_HOURS`=20；实测备份 23 分钟，与日更串行执行 |
| R4 | 备份仍在宿主单盘 | 单点 | 外置目标待定（用户未定，不擅自选） |
| R5 | Docker Desktop 引擎随登录启动（F-21） | 无人登录不跑 | DEFERRED，不宣称无人值守已验证 |
| R6 | `unknown_lifecycle` 进分母后覆盖率下降 | 可能触发 `current_coverage_gap` 冲突 | 冲突只展示不阻断；不允许调门槛或改 grace/stale 天数 |
| R7 | 旧镜像容器内 `/app/.env` | 暴露面（仅 BIND/PORT） | rc11 已无 `.env`；切镜像后自然消失，需切后确认 |
| R8 | 迁移中断后重试 migrate | `duplicate column name` | 中断即从状态包 restore，不重试 migrate（已实测） |

## 6. 部署窗口与停止条件

- 窗口：迁移 2s + 起服务验证 ≈5 分钟 + 首轮 daily ≈4–5 分钟 → **10–15 分钟**（备份已完成，不含回滚）。
- 停止条件：`verify --db` 非 ok；schema 非 0050；首轮 daily 出现非预期 block；`/healthz` 非 200；表数/行数与 §2.5 基线不符；发布产物与库不一致。

## 7. 未验证项（部署后才能关闭）

- 21:30 / 次日 07:30 自然调度 = **PENDING**；
- 连续三个交易日无人工干预 = **PENDING**；
- 生产卷上的自动备份（scheduler 触发的 `periodic`/`daily`）与 `prune` 保留策略 = **PENDING**（模块逻辑已测，生产首次运行后核对）；
- 无人登录自动运行 = **BLOCKED**（F-21，DEFERRED）。

以上不阻塞上线，但阻塞"自动运行已验收"这句话——上线后按 `production_acceptance_log.md` 逐条关闭。
