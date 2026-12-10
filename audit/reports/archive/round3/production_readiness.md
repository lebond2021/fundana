# 生产上线就绪报告（第三阶段）

生成时间：2026-12-08（Asia/Shanghai）
结论：**技术条件具备，等待用户批准后部署**。本阶段按任务书要求停在生产部署之前，生产库与生产 reports 零写入。

---

## 1. 生产现状快照（部署前）

| 项 | 值 |
| --- | --- |
| 容器 | `fundana-api` Up 3 days (healthy)、`fundana-scheduler` Up 3 days (**unhealthy**，FailingStreak 来自 12-08 07:30 那次 failed daily) |
| 镜像 | `fundana:1.0.0`（`db1306397dbd`，构建于 2026-12-04 16:06） |
| 库 | `/app/var/db/fundana.db`，`schema_migration` 最大 = `0043_publication_attempt.sql`，7.39 GB + 83.7 MB WAL |
| 发布 | `publication` generation 93 committed（`63ca7dd660cc45368fed0be0a4e5b3df`，nav_as_of 2026-12-04，12-04 21:33） |
| 最近 daily | 12-08 07:30 `failed / publish_guard_precheck`；12-07 21:30 `skipped`；12-07 07:30 `skipped` |
| 池 | fund 表 9,215 行：active 8,754 / liquidated 445 / stale 16；12-08 新入库 514 只（`estab_date` 全 NULL） |
| 净值 | 12-07 有 7,763 只（88.52% × 8,770）；12-04 有 8,259 只（94.17% × 8,770） |
| 调度 | 07:30 / 21:30 两轮，心跳正常触发（12-07 21:30:02 有 run 记录） |

## 2. 上线前置检查清单

| # | 检查 | 通过标准 | 当前 |
| --- | --- | --- | --- |
| 1 | 全量回归 | 900 项 OK | ✅ |
| 2 | 隔离回放完整发布 | replay9 21/21 阶段 ok、generation 94 | ✅ |
| 3 | 迁移可自动执行 | 0044/0045 纯 DDL，`cli` 每条命令启动即 `db.migrate` | ✅（回放库已执行到 0045） |
| 4 | 回滚镜像可用 | `fundana:1.0.0` 仍在本地 | ✅ |
| 5 | 备份 | 卷级备份落到宿主 `fund/backup/` | ⬜ 部署前执行 |
| 6 | 配置键已就位 | `config/app.yaml` 的 validation/gate 新键 | ✅ |
| 7 | 门禁阈值与实测匹配 | `mismatch_ratio` 0.022% < 1%、`date_ratio` 1.55% < 5% | ✅ |
| 8 | 用户批准 | — | ⬜ |

## 3. 部署方案（可复制执行）

### 3.1 备份（必须先做）

```bash
cd C:/Users/nick/Documents/fund
TS=$(date +%Y%m%d-%H%M)
mkdir -p fund/backup
# 库卷 + reports 卷整体打包（不压缩，约 7.4 GB + 0.5 GB）
docker run --rm -v fundana-var:/v:ro -v C:/Users/nick/Documents/fund/fund/backup:/b alpine:3 \
  sh -c "tar cf /b/var-$TS.tar -C /v . && tar cf /b/reports-$TS.tar -C /r ." \
  || docker run --rm -v fundana-var:/v:ro -v fundana-reports:/r:ro \
     -v C:/Users/nick/Documents/fund/fund/backup:/b alpine:3 \
     sh -c "tar cf /b/var-$TS.tar -C /v . && tar cf /b/reports-$TS.tar -C /r ."
# 记录当前指针与镜像
docker image inspect fundana:1.0.0 --format '{{.Id}}'
docker run --rm -v fundana-reports:/r:ro alpine:3 sh -c 'readlink /r/.publication_current'
```

> 备份前先让 SQLite 落盘：`docker compose stop scheduler api`，备份完再继续（或直接备份 db + wal + shm 三个文件，恢复时一起放回）。

### 3.2 构建新镜像

```bash
cd C:/Users/nick/Documents/fund/fund        # 构建上下文 = 仓库根（含 fundana/）
docker build -f deploy/docker/Dockerfile -t fundana:1.0.1 .
docker image inspect fundana:1.0.1 --format '{{.Id}}'
```

### 3.3 切换

```bash
cd C:/Users/nick/Documents/fund
# 1) 停调度器，避免部署过程中并发跑 daily
docker compose stop scheduler
# 2) 改 compose 里的镜像 tag（api/scheduler 共用 x-fundana 锚点）
#    image: fundana:1.0.0  ->  image: fundana:1.0.1
# 3) 起 api：serve 启动时执行 db.migrate，0044/0045 在这一步落地
docker compose up -d api
docker compose logs --tail=50 api
# 4) 手动跑首轮（一次性容器，与 scheduler 同镜像同卷）
docker run --rm --name fundana-deploy1 -e TZ=Asia/Shanghai \
  -v fundana-var:/app/var -v fundana-reports:/app/reports \
  --entrypoint python fundana:1.0.1 -m fundana daily --types bond --force --quiet
# 5) 首轮通过后起调度器
docker compose up -d scheduler
```

首轮耗时参考：回放 186.9–193.7 s（本地 NVMe + 同规模库）。

### 3.4 首轮预期输出（回放实测）

- `run_context`：nav_as_of = 当日可用的最新有效净值日，universe ≈ 8,089（首轮 12-08 会把 514 只 `discovered_today` 排除，下一轮才进池）
- `screen`：universe ≈ 8,078、base_pass ≈ 3,075、formal ≈ 160、locked ≈ 12
- `publish`：generation 94、`publish_verify problems=[]`、pointer 指向新 run
- `lifecycle`：ok（raw 缓存缺失已修）
- 榜单：稳健 36 / 增强 12 / 核心 46 / 核心10 10 / 长期 20 / 观察 107 / 锁定 12 / 新锐 30（**具体数字随当日数据变化**）

## 4. 部署后验证清单

| # | 验证 | 命令/断言 | 通过标准 |
| --- | --- | --- | --- |
| 1 | 容器健康 | `docker compose ps` | api/scheduler 都 healthy |
| 2 | 迁移 | `select max(version) from schema_migration` | `0045_run_context_screen_link.sql` |
| 3 | 运行上下文 | `select nav_as_of,metric_as_of,universe_size,coverage_pct,screen_run_id from run_context order by business_date desc limit 1` | nav_as_of = metric_as_of，screen_run_id 非空 |
| 4 | 筛选一致性 | `select nav_as_of,metric_as_of,base_pass_count,formal_count,published_count from screen_run order by created_at desc limit 1` | nav_as_of = metric_as_of，formal > 0 |
| 5 | lookahead | `freshness_json.metric.lookahead_rows` | 0 |
| 6 | 门禁证据 | `validation_hard_block` / `validation_date_alignment` / `validation_cross_source` | 三段均 pass（cross_source 允许 warn） |
| 7 | 发布 | `select generation,status,nav_as_of from publication order by generation desc limit 1`；`readlink /app/reports/.publication_current` | committed、pointer 指向该 run |
| 8 | API | `curl -s localhost:8091/api/v1/healthz`、`/api/v1/health/daily` | 200 且 status ok |
| 9 | 页面 | `http://localhost:8091/` 首页与榜单页 | 200，榜单有数据 |
| 10 | 调度 | 心跳 `next_run`、`last_exit` | next_run = 21:30，last_exit = 0 |
| 11 | 21:30 轮 | 不 force，等自然触发 | 有 run 记录；若 skipped，`notes` 必须含 `reason` 与 `coverage_pct`（U-04 修复生效） |

## 5. 回滚方案

| 级别 | 触发条件 | 操作 | 影响 |
| --- | --- | --- | --- |
| R1 镜像回退 | 新版本在首轮或 21:30 轮失败且定位不到 1 小时内可修的因 | compose 镜像改回 `fundana:1.0.0` → `docker compose up -d api scheduler` | 0044/0045 已建的表/列对旧代码无害（旧代码不读新表，`nav_cross_check` 新增列可为 NULL）；无需回滚数据 |
| R2 配置回退 | strict 容差或门禁阈值导致误 block | `config/app.yaml`：`validation.nav_strict_enabled: false` / 调高 `gate.date_shift_ratio_max` / `gate.mismatch_ratio_max` | 只影响判定口径，不改数据；改完重启 api + scheduler |
| R3 发布回退 | 新 generation 榜单明显异常（如 formal 骤降 >50%） | `ln -sfn runs/<上一代> /app/reports/.publication_current`（publication 目录保留历史） | 页面立刻回到上一代榜单 |
| R4 数据回退 | 迁移或写入造成库损坏（概率极低，均为 INSERT/ALTER） | 停容器 → 用备份 tar 还原 `fundana-var` → 起旧镜像 | 丢失部署后产生的 run 记录，净值数据可重抓 |

回滚点顺序建议：R3（最快、影响最小）→ R2 → R1 → R4。

## 6. 需用户确认（5 条）

1. **池口径参数**：`universe.grace_days=90`、`universe.max_stale_days=365`。当前池 8,089（included 8,088 + 1 grace）；改 30/60/120/180 天对覆盖率影响 <0.25 个百分点，但对「新发债基多久算缺数据」有语义差异。
2. **`gate.soft_ratio_warn`**：现设 0.05，而回放同日同源 soft 占比 3,136/8,939 ≈ **35%**，等于每天都会 warn。建议改为 0.40（只在异常升高时告警），或保持 0.05 但接受每日 warn。
3. **`gate.require_cross_source`**：现为 false（跨源样本为 0 时只 warn）。建议先观察一周，跨源可比行稳定后再转 true。
4. **首轮是否 `--force`**：建议是（立刻补发 12-07，不等 21:30）；若希望完全按自然调度走，则首轮只在 api 启动时完成迁移，等 21:30。
5. **补发范围**：12-05（周六）、12-06（周日）无净值数据，无法补；12-07 由首轮补发。是否需要在报告里标注「12-05/06 为周末、非缺口」由你定。

## 7. 风险与未完成

**风险**

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| 首轮 12-08 覆盖率可能不足 90% | 有效日停在 12-07，21:30 轮可能 controlled_skip | 属正常业务跳过；`notes` 现在带 coverage/by_reason，可判读 |
| 12-08 新入库 514 只在下一轮进池 | 12-09 池扩到 ~8,600，历史日覆盖率被稀释，可能连续 skip | 分母已改为池内统计，且 `discovered_today` 只推迟一天；若持续 skip，需调 grace 或看 `stale_no_nav` |
| 迁移在生产库首次执行 | 0044 建两张表 + 4 个 ALTER | 纯 DDL、无回填，回放库实测 <2 s；已备份可回滚 |
| 每日 soft 3,000+ 行 | 门禁每天 warn（若 `soft_ratio_warn` 不改） | 见确认项 2 |
| 调度器 unhealthy 状态残留 | `docker compose ps` 显示不健康 | 新镜像首轮成功后 FailingStreak 自动清零；必要时 `docker compose restart scheduler` |
| Docker Desktop 引擎随登录启动 | 无人登录时不跑 | 既有已知限制，需改 Windows 服务或 WSL2 systemd（本阶段未做） |

**未完成（需另立阶段）**

1. 两层宇宙统一（`bond` 池与全市场池各算一套）。
2. 新锐榜真正过经理门/风险门（当前仍以规模+收益为主）。
3. `rank.risk_as_cap_only` 的 shadow 对照（现为 false）。
4. 生产库历史 19 万条旧语义 `nav_cross_check` 行不回填（gate 已按当日限定，不影响判定）。
5. 东财长历史单一来源风险（腾讯 `year_all` 可作备份，但未接为日常源）。
6. 真正无人值守（Windows 服务化 / WSL2 systemd）。

## 8. 上线后 24 小时观察项

| 时间点 | 观察 |
| --- | --- |
| 部署后 10 min | 首轮 21 阶段全 ok、generation +1、pointer 生效、`/api/v1/health/daily` 200 |
| 部署后 1 h | 首页/榜单页数据正常；`screen_decision` 里 `metric_lookahead` = 0 |
| 21:30 轮 | 是否 skipped；若 skipped 看 `run.notes` 的 `coverage_pct/by_reason` |
| 次日 07:30 轮 | 池规模变化、`discovered_today` 数量、覆盖率是否回到 90% 以上 |
| 次日 09:00 | `nav_cross_check` 的 `mismatch_ratio` / `date_ratio` 是否稳定；`validation_cross_source` 是否仍 warn |
| 连续 3 日 | generation 每日 +1、tracker 的 held/returned/exited 是否合理 |

## 9. 确认与执行记录（2026-12-08 13:20 起）

用户于 2026-12-08 13:18 回复「可以，确认」，对第 7 节的 5 条待确认逐条放行。执行记录：

| # | 待确认项 | 决定 | 落地 |
| --- | --- | --- | --- |
| 1 | `universe.grace_days` / `max_stale_days` | 90 / 365 | 保持代码默认（`fund/fundana/runcontext.py:32-33` = 90 / 365），**不写进 `config/app.yaml`**——`universe` 参与 `config_hash`，加键会让历史批次与冻结阈值对不上 |
| 2 | `gate.soft_ratio_warn` | 0.05 → **0.40** | `fund/config/app.yaml:187`，注释附实测比例（同日同源 soft 3,136/8,939≈35%） |
| 3 | `gate.require_cross_source` | 保持 **false**，观察一周再议 | 未改；跨源当日样本为 0 时只 `validation_cross_source` warn |
| 4 | 首轮是否 `--force` | **是** | 部署后立即以 `--force` 跑一轮，把发布从 12-04 推到 12-07，不等 21:30 |
| 5 | 12-05/06 周末无净值是否标注 | **是** | 归为「非交易非缺口」，口径写进 `regression_test_report.md` §6 与 `audit_changelog.md` 第 9 节（`nav_gap_queue` 只排「应收未收」，周末不进队） |

部署执行（按第 3 节顺序）：

| 步骤 | 命令/动作 | 结果 |
| --- | --- | --- |
| 备份 | `backup/20261208T1320/fundana-var-20261208T1320.tar.gz`（2,088,448,214 B，含 SQLite `backup()` 一致性快照 + freeze/raw/state）、`fundana-reports-20261208T1320.tar.gz`（36,742,653 B） | ✅ |
| 构建 | `docker build -f deploy/docker/Dockerfile -t fundana:1.0.1 .` | ✅ 镜像内迁移到 0045、`runcontext` 默认 90/365 |
| 停调度 | `docker compose stop scheduler` | ✅ |
| 切 API | `docker compose up -d api`（compose image 改 1.0.1） | ✅ healthy；`schema_migration` 最大 = `0045_run_context_screen_link.sql`，65 张表，`run_context`/`universe_scope` 已建，`nav_cross_check` 新增 `pair_kind/basis/date_a/date_b` |
| 首轮日更 | 一次性容器 `python -m fundana daily --types bond --force --quiet` | ✅ `RC=0`、24/24 阶段 ok、`generation 94`，详见 §10 |

## 10. 生产首轮结果（2026-12-08 13:27，真机）

| 项 | 值 |
| --- | --- |
| 命令 | 一次性容器 `python -m fundana daily --types bond --force --quiet`（镜像 `fundana:1.0.1`） |
| 结果 | `RC=0`、`status=ok`、`stages 24/24 ok`、`elapsed_s 191.3` |
| 上下文 | `run_context`：`business_date=2026-12-07`、`nav_as_of=metric_as_of=2026-12-07`、`universe_size=8089`、`covered_on_as_of=7494`、`coverage_pct=92.64`、`universe_hash=30dc82c46792815900adb72839d2641c0bf4ffa5`、`screen_run_id=20261208T132728-screen-4553f3` |
| 指标 | `funds 8089 / computed 8088`；`freshness.metric`：`metric_as_of=2026-12-07`、`current_pct=96.53`、`lookahead_rows=0`；warnings 只剩 `nav_behind_business_date` / `metric_missing` |
| 筛选 | `universe 8078`、`base_pass 3075`、`formal 160`、`locked 12`；门禁三段全过 |
| 发布 | `generation 94`、`publication_id=48069f312c1548bea388553e2815cfc2`、`publish_verify problems=[]`、`attempt: committed`、pointer → `runs/20261208T132728-screen-4553f3/revisions/48069f31…` |
| 榜单 | 稳健 36 / 增强 12 / 核心 46 / 核心10 10 / 长期 20 / 观察 107 / 锁定 12 / 新锐 30 |
| 与 12-08 失败轮对照 | nav_as_of 12-04 → **12-07**；metric_as_of 与 nav_as_of 对齐；universe 8,759 → 8,078（池口径）；base_pass 0 → **3,075**；formal 0 → **160**；`metric_lookahead` 7,492 → **0** |
| 健康页 | `/api/v1/health/daily` 整体 `ok`（run/nav/publish/scheduler/gap 五项全 ok） |
| 前端 | 首页 200、`/api/v1/rankings` 200（正式榜单）、`/api/v1/meta/labels` 200、`/api/v1/locked` 200 |
| 调度器 | 已 `docker compose up -d scheduler`；心跳 `next_run=2026-12-08T21:30`、`slots=[07:30,21:30]`；继承的 `last_exit=1`（12-08 07:30 失败）按「被 13:27 成功轮覆盖」清零并留 `note` |

**部署中发现并修复**：`/api/v1/health/daily` 仍在用 fund 全表池口径（报有效日 12-04、warn），与已发布的 12-07 矛盾 → 改为以 `run_context` 为准（`core_repair_report.md` §12.1 T20），补 2 项回归；修复后同一接口 `nav.status=ok`、`lag_days=0`。

**仍未验证**：21:30 那轮走正常判定（不带 `--force`），结果取决于当时 12-08 净值披露进度——可能 `skipped`（有效日未前进）也可能正常发布。这是设计内行为，判读看 `run.notes` 里的 `coverage_pct/by_reason`。

## 附录 A：阶段状态校正（2026-12-08 14:20 第四阶段追加；正文保留历史原貌，不删改）

本节由第四阶段生产稳定性验收追加，用于消除本文与后续阶段的状态矛盾。以本节为最终状态。

| 项 | 正文（历史） | 最终状态（2026-12-08 14:20 实测） |
|---|---|---|
| 生产 schema | 0043 | **0045**（0044/0045 于 13:24 部署时应用；`PRAGMA quick_check=ok`） |
| 生产 generation | 93 | **94**（`publication_id=48069f312c1548bea388553e2815cfc2`，run `20261208T132728-screen-4553f3`，nav_as_of=2026-12-07，13:28:09 committed） |
| 部署状态 | 未部署 | **已部署** `fundana:1.0.1`（image id 7e72ad867f87），api/scheduler 两容器 healthy、Restarts=0 |
| 生产首轮阶段数 | 21/21 | **24/24**（隔离回放 replay9 才是 21/21；两者口径不同，不可混用） |
| 测试口径 | 「907 项 OK」 | 907 = 运行 907、**通过 896**、skipped 11；应表述为「896 通过 / 11 跳过 / 共 907」 |
| 第二轮请求数 | 92 | 96 次请求去重后 **92 次业务请求**（EID-01 30 / EM-03 46 / EM-02b 16）；第一轮 124 次含 14 行重复；两轮 pcap 合计 220 行 |
| 生产运行状态 | 停摆 | gen 94 已发布；但 12-08 07:30 自动轮真实失败（`as_of_mismatch`），13:24 靠 `--force` 成功，**自动调度尚未通过验收** |

证据与后续见：`production_stability_report.md`、`run_context_integrity_report.md`、`data_quality_validation.md`、`rollback_validation_report.md`、`remaining_findings.md`、`next_phase_plan.md`。



