# Stage 5.1 最终上线就绪报告（stage5_final_readiness）

生成时间：2026-12-08 22:40（Asia/Shanghai）。作者：本轮执行代理（大肥鱼 / lead）。
对象：用户 m06012 的 Stage 5.1 收尾任务——G1…G7 硬前置验收、受控生产部署、三份交付文档。
仓库：`C:/Users/nick/Documents/fund/fund`；宿主 Python `.venv/Scripts/python.exe`；Docker 29.9.3 / compose v5.7.0 / linux-x86_64。

## 0. 结论摘要

| 项 | 结论 |
| --- | --- |
| 最终候选镜像 | 隔离验收用 `fundana:1.0.2-rc11`（`sha256:ca932c0e…`）；生产运行态为 `fundana:1.0.2-rc13`（`sha256:83446bf2…`，见 §13）。rc12/rc13 与 rc11 的 121 个 `fundana/**/*.py` 业务代码逐一同哈希（`BUSINESS_CODE_IDENTICAL_RC11_RC12`），差异只有 `deploy/docker/scheduler.py`（D-1 心跳）与 `fundana/ops_health.py`（两条告警） |
| G1 生产一致性状态包 | **通过**（23m7.5s / 7,621,335,629B / verify ok / 已保护） |
| G2 状态包独立恢复 + 真实 API | **通过**（restore 817.6s → 迁移 → 8 个接口全 200） |
| G3 真实 0045→0050 迁移 | **通过**（migrate 2.06s / 幂等 / quick_check ok / 行数不变 / verify --db ok） |
| G4 Gen94 归因与日期分类纠正 | **通过**（归因已改写；日期证据分级 + F-24 根因 + 统计重算） |
| G5 最终镜像回归 | **通过**（镜像内 1,044 收集 / 12 跳过 / 1,032 执行全 OK） |
| G6 真实数据隔离回放 + 无 --force 发布 | **通过**（rc10 已端到端发布 gen95；rc11 复验见 §7.6） |
| G7 部署步骤 / 停止条件 / 回滚 | **通过**（§9、§10 落文；1.0.1 在 0050 上的实际后果已实测） |
| 总判定 | **GO → 已执行**：2026-12-08 23:00 迁移 0050、23:01 首轮 auto daily 发布 gen95、23:39 切 rc12、23:49 切 rc13。生产写入与部署事实见 §13 与 `stage5_deployment_report.md` |

本轮新增 4 个缺陷（F-24…F-27），全部有代码修复 + 隔离证据；累计 27 项中 FIXED 26 / DEFERRED 1（F-21 Docker Desktop 随登录，属基础设施决策）。**FIXED 只表示代码 + 隔离验证通过，生产生效状态见 `findings_closure_matrix.md` 的三态表。**

## 1. 范围与不做

做：G1–G7 验收、§七 五项上线相关安全检查、§八 部署顺序、§九 回滚验证、三份交付文档、修订两份既有文档。
不做（用户明确划界）：不新增外部 API、不接 EM-03、不做主动债基自建估值、不做非必要策略调整、不重建完整历史 PIT、不做无人值守基础设施改造、不重发 Gen 94、不改质量门槛/测试断言/异常率阈值。

## 2. 生产基线（部署前实测，2026-12-08 20:30）

- 容器：`fundana-api`、`fundana-scheduler` 均 `fundana:1.0.1`（`sha256:7e72ad867f877f841e49af8b4ad3894811ddf63777fbcbc8e35cc16dabceefc6`），Up 7h healthy。
- schema：`0045_run_context_screen_link.sql`（applied 13:24:19）。
- 发布：generation 94 = `48069f312c1548bea388553e2815cfc2` / run `20261208T132728-screen-4553f3` / nav 2026-12-07 / committed 13:28:09；指针指向 `runs/20261208T132728-screen-4553f3/revisions/48069f31…`。
- 运行任务：无未完成 run；最近 run 为 12-08 13:24–13:28 的 daily/fuse/screen success。
- 写入口：scheduler（已停）+ 手工 CLI/一次性容器；API 只有 `POST /api/v1/query`（read_only）与 watchlist 增删，不碰业务表。
- 磁盘：宿主 C: 631G 可用；生产卷 `/app/var` 约 15G（db 14G、raw 73M、freeze 156M）。
- 维护窗口：**20:57:23 `docker stop -t 30 fundana-scheduler`** 起进入；api 保留（只读可用性）。

## 3. 本轮发现与修复

### 3.1 F-24 采集把净值日期写旧（P1，真根因）

- 现象：12-08 的 `src_snapshot_status` 30,099 行只引用 2 个 raw 响应（30,000 行 `775ed21dbe16` = 13:25:02 的全市场快照 4,460,218B；99 行 `cca0e48edd60` = 07:30 旧 body）。
- 逐行比对原始响应：**date_mismatch 27,314 / value_mismatch 0 / match 2,785**。样本 000003：库 `unit_nav=0.9080, nav_date_md=12-04`，原始响应同值但日期 12-07。
- 根因：`fund/fundana/collect.py` 的 `collect_status` upsert `ON CONFLICT(business_date,code) DO UPDATE` 只更新值，漏了 `nav_date_md`/`observed_at`。同日两轮采集后值被刷新、日期停在上一轮。
- 修复：upsert 同时更新 `nav_date_md/name/type_text/min_purchase/fee_pct/flag_code/observed_at/raw_sha256`。
- 验证：G6 隔离 daily 实测 `stale_snapshot_date=0`（修复前同一批数据 7,816 行库内日期陈旧）。

### 3.2 F-25 日期异常的证据分级（P1）

- 分类顺序：`pass → alt_hits（证据判定）→ soft → latest_v`；`date_shift_confirmed` 只接受「原始响应日期」或「第三方来源同日同值」两类证据，纯数值命中一律 `date_shift_suspected`（`evidence=value_only`）。
- 实测支撑（近 10 个交易日，8,282 只、91,529 个相邻日对）：**9,286 对（10.15%）数值完全相同**，4,090 只有过同值对，最长连续 13 个交易日同值。数值相等不能证明日期。
- 同日 pass 但数值也命中另一日 → `ambiguous_equal_dates` 仅计数不改判（G6 实测 4,692）。

### 3.3 F-26 `publication.context_id` 未落库（P2）

- 隔离 daily 实测 gen95 的 `publication.context_id` 为 NULL，`screen_run.context_id` 有值 → 发布与不可变上下文在库里断链，只能靠 run_id 反查。
- 修复：`publish/commit.py` 的 INSERT 与 ON CONFLICT 都写 `context_id`；新增 `test_commit_records_context_id`。

### 3.4 F-27 后台心跳导致 WAL 快照失效（P1）

- 隔离 daily 首次出现 `cross_check`/`cross_sample` 报 `database is locked`，`metrics` 段 8,088 只全失败。
- 对照实验 `stage51/snapshot_conflict.py`：主连接跑 `cross.check_daily`，另一条连接每 2s 心跳 + commit → 25.0s 后 `OperationalError: database is locked`（12 次 beat）；不开心跳的同一函数 25.3s 成功写入 17,061 行。
- 机制：WAL 下第二条连接的 commit 推进 WAL，主连接读快照失效，下一次写立即 BUSY。
- 修复：删除后台线程，`Lease.beat()` 改在主连接上更新 + commit，并在 6 个阶段边界调用（run_context 后、cross_sample 后、metrics 后、fuse 后、publish_precheck 前等）。
- 验证：G6 daily 250.3s 全阶段 ok，心跳 22:20:10 → 22:23:50 正常推进。

### 3.5 §七.1 锁丢失后的执行保护

- `daily_lock.fence` 单调递增；`Lease` 记录 fence；`beat()` 用 `WHERE owner=? AND fence=? AND released_at IS NULL`；`check()/require()` 失败抛 `LockLost`。
- `publish.commit(guard=lease.check)` 在门禁之后、写指针之前再校验一次；`cli publish` 与 `recovery.forward_republish` 入口先取锁（`LockHeld` → 拒绝）。
- `set_run_id` 带 owner 条件，旧进程不会改写新持有者的 run_id。
- 证据：`LockTest` 13 项（含接管后 `check()=False`、`beat()` 被拒、心跳真实推进、旧持有者不误释放）。

### 3.6 §七.2 正式榜部分异常

- `guard._board_scope_counts` 用 `screen_decision.style_code` 判定作用域；单榜 0 只分三态：合法空榜（warning）、未评估（warning）、**上期有本期计算未执行（problem `formal_board_regressed`）**。
- 证据：G6 门禁 `enhanced_empty` warning + `board_ratio not_applicable`，没有被判成计算失败；`test_publish_guard` 21 项。

### 3.7 §七.3 PIT 能力边界（口径纠正）

- `fund_metric_snapshot` **不是空表**：248,763 行、8 个季度快照（2024-12-31…2026-09-30）；`fund_metric_daily` 自 2026-12-01 起才有逐日行（12-08 = 24,264 行）。
- 能力边界：季度快照 + `end_date<=as_of` 截断 + 近 6 个交易日逐日。**不是完整历史 PIT**。
- 门禁 `pit_provenance`：当日 pass（G6 实测"指标来自 daily 快照 as_of=2026-12-08，7,861 只/20,163 行"）；历史日只落 `recomputed` → block（有意）。本阶段不补造历史快照。

### 3.8 §七.4 raw 证据身份

- `raw_object.origin`（original/refetch）+ `replaces_sha`；`refetch_missing` 用 `raw_origin="refetch", raw_replaces=<旧 sha>`。
- G6 实测：original 91,440 / refetch 13；巡检扫 500 只、重取 20 次（12 成功 / 8 失败）。
- 语义：refetch 是"重新取得的替代响应"，**不是恢复原始对象**；原始对象缺失只能保留 `missing` 标记。

### 3.9 §七.5 自动备份独立性

- 备份不再依赖 daily 成功：`backup_due()` 按 `FUNDANA_BACKUP_MIN_INTERVAL_HOURS`（默认 20h）周期触发（label=`periodic`），daily 成功时额外触发一次（label=`daily`）。
- 启动宽限：`FUNDANA_BACKUP_STARTUP_GRACE_HOURS`（默认 1h）内"从未成功备份"不作为不健康判据，避免 `depends_on: service_healthy` 启动死锁。
- 证据：`SchedulerBackupTest` 7 项（含"daily 连续失败仍有周期备份""启动宽限内健康"）。

## 4. Gen 94 归因纠正（m06012 §二）

| 轮次 | screen_run | nav_as_of | base_pass | formal | 结果 |
| --- | --- | --- | --- | --- | --- |
| 早间失败轮 | `20261208T073224-screen-75f289` | 2026-12-04 | 0 | 0 | run `20261208T073001-daily-ab8b5c` failed，`notes=publish_guard_precheck`；publication_attempt 无该 run 任何行 |
| **真实 Gen 94** | `20261208T132728-screen-4553f3` | 2026-12-07 | **3075** | **160** | publication gen94 `48069f31…` committed 13:28:09，attempt 6，发布 48 只 |

- `stage5_migration_validation.md` §6 的 `as_of_mismatch` 与 `formal=0` 来自早间失败轮，**不是 Gen 94**；已在同文件 §8.1 就地校正。
- Gen 94 从未在新门禁下运行，属于"新证据缺失"，不是"被新门禁拦下"；**不补造 context_id / validation_batch**，也不重发（用户指示）。
- 新版门禁若今天原样跑 Gen 94，会因 `validation_context`（无 context_id）与 `validation_batch`（无批次）block，其余检查（跨源、日期、PIT、空榜）在事故行上均已实测可通过或仅告警。

## 5. 日期分类：证据标准与实测（m06012 §三 八问逐条）

| # | 问题 | 实测/结论 |
| --- | --- | --- |
| 1 | 不同日期同值是否被 pass 提前吞 | 是，且**只计数不改判**：G6 `ambiguous_equal_dates=4,692`（同日 pass 8,273 中），保持 `same_day`，同时单独暴露，供人工/后续证据升级 |
| 2 | 连续多日净值完全相同 | 近 10 日 91,529 个相邻日对中 9,286 对（10.15%）同值；4,090 只有过同值对；最长连续 13 日 |
| 3 | 单一相邻日命中 vs 多日同时命中 | 同日 pass 且命中另一日 4,692 行（"多日命中"占多数）；G6 的 29 条疑似中，按 `fund_nav_daily` 精确回溯 1 条单日命中、28 条在净值表无同值（值来自快照侧，故无法用净值表反证）→ 全部只能 suspected |
| 4 | 供应商日期字段滞后但数值已更新 | 本轮实测为**我方写旧**（F-24），不是供应商滞后：27,314 行日期与原始响应不符、值 0 不符；修复后 0 行陈旧 |
| 5 | 净值日期一致但数值真实冲突 | G6 daily 批次 mismatch **0**；跨源抽样 mismatch 1（1,415 行中，dj_nav） |
| 6 | 日期缺失或无法确定 | `missing` 345 / `undetermined` 55（unit_nav 8,703 行口径） |
| 7 | 统计分母 | 分母 = `unit_nav` 行数 8,703；`date_issue = confirmed + suspected + stale + undetermined = 85` → **0.98%**；`comparable`（同日可比值）= 8,273，只用于 mismatch/soft 比率，不稀释日期异常 |
| 8 | 质量控制是否被分类放宽 | 否。confirmed 需要第三方/原始日期佐证，本轮 **confirmed=0**；suspected/undetermined/stale 全部进 `date_issue` 分子，改分类不会降低门禁比率；阈值 `date_shift_ratio_max` 仍 0.05 未动 |

门禁实际读到的数值（G6 gen95 的 `validated.json`）：`"已证实错位 0 / 疑似 29 / 滞后 1 / 无法定位 55（占 8703 行 0.98%；库内日期陈旧 0，数值同时命中两日 4692）"`。

## 6. 统计与报告数字重算（m06012 §四）

1. `stage5_migration_validation.md` §5.1 矩阵 3,133+80+1+1+2 = **3,217**；§5.2 的 3,246 是 `unit_nav`+`nav_date` 双字段重复计数，已作废。加 56 条 undetermined → 3,273/8,703 = **37.608%**（原写 37.94%）。已在该文件 §8.2 校正。
2. `findings_closure_matrix.md` 摘要与总表矛盾已修：现为 **FIXED 26 / DEFERRED 1**（27 项）。
3. 测试数：907 → 宿主 1,044 收集 / 11 跳过 / 1,033 执行全 OK（净增 **137**）；镜像 rc11 内 1,044 收集 / 12 跳过 / 1,032 执行全 OK（容器缺 zstd 命令行多跳 1 项）。
4. 备份耗时三个数字已分开：错配体 22m2s（作废体）、一致体 21m40s、**G1 生产状态包 23m7.5s**。
5. Gen 93 的**发布净值日** = 2026-12-04；**数据库最新净值日**在生产为 12-07（部署后首轮会到 12-08），两者不同概念，文档已分开写。
6. 最终候选统一记录为 **rc11 `sha256:ca932c0e…`**；rc1–rc10 只作过程记录，不与最终版本混用。
7. "142 项专项测试"是 9 个新模块自身用例合计，不等于全量净增。

## 7. G1–G7 验收状态

### 7.1 G1 生产一致性状态包（通过）

- 命令：`docker run --rm --user 0 -v fundana-var:/app/var:ro -v fundana-reports:/app/reports:ro -v C:/Users/nick/Documents/fund/fund/backups/prod-pre102:/backup --entrypoint python fundana:1.0.2-rc7 -c "…backup.create(out=/backup, label=pre-1.0.2, include_raw=True, prune=False)"`
- 结果：目录 `backups/prod-pre102/20261208T205752-pre-1.0.2`，耗时 **1,387.5s（23m7.5s）**，total **7,621,335,629B**。
- 组成：`fundana.db` 7,495,720,960B（sha256 `bb2348bd…`）、`reports.tar.gz` 51,292,708B（`eabd2255…`）、`raw.tar.gz` 74,302,460B（`60f88f9f…`）、config 三件套（`0ae232eb…`/`cbcf222f…`/`2d22ab3c…`）。
- 一致性：库 `PRAGMA quick_check=ok`；reports 与 DB **同为 generation 94**（`reports.consistent_with_db=true`、`pointer_matches_state=true`）；`out_inside_production_volume=false`；`verify() ok=true problems=[]`；已打 `PROTECTED` 标记（`prune` 跳过）。
- 缺口（如实记录）：manifest 的 `app.image`/`image_id` 为空——备份命令未传 `FUNDANA_IMAGE` 环境变量。镜像身份单独记录为 `fundana:1.0.1 sha256:7e72ad86…`。不影响恢复正确性，但"配置及镜像版本与备份目标状态相符"这一条靠外部记录而非 manifest 自证。

### 7.2 G2 状态包独立恢复 + 真实 API（通过）

- 恢复（rc9/rc10，backup 模块未变）：`restore('/backup/20261208T205752-pre-1.0.2','/restore')` → `ok=true, problems=[], restore_s 817.6, db_copy_s 765.0, reports_extract_s 4.1, report_files 7,860, startable=true`，`recovery_point={gen 94, nav 2026-12-07, schema 0045, reports_generation 94, reports_consistent true}`。
- 真实 API：迁移后起 `fundana-g6-api`（`127.0.0.1:8192:8091`，`--user 0`，`/app/var`、`/app/reports` 指向 `/restore`），8 个接口全 200：`healthz`(tables 73)、`health/daily`(warn)、`publications/current`(gen 94)、`publications/summary`、`rankings`(36)、`universe/coverage`、`search?q=000003`(1)、`schema`(73)。原始输出 `stage51/g6_api.json`。
- 踩坑记录（运维必读）：①容器里 `ln -sfn /restore/var /app/var` 在 `/app/var` 已是目录时会建出 `/app/var/var`，服务仍读镜像内空库 → 必须先 `rm -rf /app/var /app/reports` 再建链；②容器内直接 `python /s/xxx.py` 会被 MSYS 改写成 Windows 盘符路径，必须 `python -c "runpy.run_path('/s/xxx.py')"`；③探测宿主端口需 `--network host`。

### 7.3 G3 真实 0045→0050 迁移（通过）

- 库：`fundana-g6`（G1 状态包恢复出的真实生产 0045 副本）。
- 结果：applied `0046/0047/0048/0049/0050`，**migrate_s 2.06**；再跑返回 `[]`（幂等）；`quick_check=ok`；`foreign_key_violations=0`；表 67→75。
- 行数不变：publication 93 / fund 9,215 / fund_nav_daily 10,434,860 / screen_run 129 / fund_metric 218,052 / nav_cross_check 401,125 / raw_object 91,424 / run_context 1 / universe_scope 9,215；`daily_lock` 迁移后建表 0 行。
- 中断行为：对 0045 副本手工 `executescript` 0046 后不记版本再 migrate → `OperationalError: duplicate column name: batch_id`，表数不变。**结论：迁移中断不能重试 migrate，只能从状态包重新 restore。**
- 迁移后 `verify --db`：`ok=true`，`db.ok=true`，gen 94，`publication_id 48069f31…`，`state.committed_at 2026-12-08T13:28:09+08:00`，`file_count 252`，`problems=[]`。

### 7.4 G4 归因与证据标准纠正（通过）

见 §4、§5、§6。要点：Gen94 归因改写（早间轮 vs 真实轮）、F-24 根因、confirmed 需第三方、统计 3,273/8,703=37.608%。

### 7.5 G5 最终镜像回归（通过）

- 镜像内（rc11）：`Ran 1044 tests in 282.130s — OK (skipped=12)` → 1,032 执行全通过。
- 宿主工作树（rc11 同源）：**1,044 收集 / 11 跳过 / 1,033 执行全 OK**（193.587s，含 F-26 新增用例）。
- 定向：`test_publish` + `test_publish_guard` 30 项 OK；`LockTest`/`test_daily_lock`/`test_daily_no_force`/`test_run_snapshot`/`test_validation_batch` 全通过。

### 7.6 G6 真实数据隔离回放 + 无 --force 发布（通过）

**第一轮（rc10，卷 fundana-g6，来自 G1 状态包）**：`python -m fundana daily --source manual`（不带 `--force`），耗时 **250.3s**，run `20261208T222010-daily-66bd58` status success，`notes="types=bond force=False trigger=manual"`，**发布 generation 95** = `eed2509b1b3f449d89036fe036272765`（run `20261208T222339-screen-0589ea`，nav/metric 2026-12-08，committed 22:24:20，attempt 7 committed）。

关键数字（真实数据，非模拟）：

| 项 | 值 |
| --- | --- |
| 应披露池 | 8,228（included 8,088 + grace 1 + unknown_lifecycle 99 + no_nav_never 40…） |
| 已取得最新正式净值 | 7,487（覆盖 **90.99%**，门槛 90%） |
| 监控池 / 筛选池 | 9,215（84.23%）/ 7,487（当日 100%） |
| 新基金 / unknown_lifecycle | 629 只（30 日窗，补全 45.63%）/ 99 只（进分母并报冲突码） |
| 有效净值日 | 2026-12-08（nav 12-08 = 7,762 行） |
| 缺口队列 | 入队 2,098（historical 1,486 / missing_on_as_of 473 / never 139），gave_up 0 |
| 指标 | as_of 2026-12-08（fund_metric_daily 24,264 行；门禁读 7,861 只/20,163 行） |
| 正式筛选 | universe 8,206 / base_pass 3,077 / formal 105 / locked 7 / 发布 56（折叠 49：company_cap 28、family_rep_lost 21） |
| validation_batch | `daily-c0221cc5709bb813`，17,061 行，business/nav 均 12-08，completed 22:20:53 |
| 日期分类 | same_day 8,273 / suspected 29 / stale 1 / undetermined 55 / missing 345；confirmed 0；`date_issue` 85 = **0.98%**；ambiguous 4,692；库内日期陈旧 0 |
| 门禁 | status **warning**、blocks **[]**：warnings = enhanced_empty / forward_not_ready / valuation_unavailable / stale_publication / board_drift / board_turnover / dsr_skill；validation_context、validation_batch、跨源（1,415 行/93 交易日/0.07%）、日期对齐、PIT、阈值冻结（42 条）全部 pass |
| publication_attempt | attempt 7 = committed（gen 95） |
| tracker | formal 56，entered 5 / held 32 / returned 19 / exited 16 |
| 锁 | owner `f68183952372:12:32fed167`，fence 1，心跳 22:20:10→22:23:50，22:25:06 释放 |

**第二轮（rc11 复验，卷 fundana-g6b，同一 G1 状态包）**：目的 = 在**最终候选镜像**上重做 G2/G3/G6，并验证 F-26（`publication.context_id`）。步骤与结果见 §7.7。

### 7.7 rc11 复验（最终镜像上的 G2/G3/G6）

卷 `fundana-g6b`，来源同一 G1 状态包。

- **恢复**：`ok=true problems=[]`、`restore_s 922.4`、`db_copy_s 752.8`、`reports_extract_s 3.6`、`report_files 7,860`、`startable=true`、recovery_point gen 94 / nav 12-07 / schema 0045 / reports gen 94 consistent。
- **迁移**：0046–0050 applied at `22:46:20–22:46:21`（约 2 s），表 75，行数不变（publication 93 / fund 9,215 / fund_nav_daily 10,434,860 / screen_run 129 / fund_metric 218,052 / nav_cross_check 401,125 / raw_object 91,424 / run_context 1 / universe_scope 9,215；daily_lock 0 / validation_batch 0 / run_context_v2 0）。
- **verify --db**：`ok=true`，gen 94，`publication_id 48069f31…`，`file_count 252`，problems `[]`。
- **API**：8 接口全 200（`g6b_api.json`：healthz / health-daily / publications-current / publications-summary / rankings / universe-coverage / search / schema）。
- **无 `--force` daily（rc11）**：`elapsed 448.9s`，run `20261208T225110-daily-a04d8c` success，`notes="types=bond force=False trigger=manual"`，**发布 generation 95** = `c824ee14e2a147c6a1088e8ac04585a7`（run `20261208T225803-screen-c5ec28`，nav/metric 2026-12-08，committed 22:58:39，attempt 8 committed）。
  - **F-26 验证：`publication.context_id = 2f6baff434e554b511f6c67af6f517f5` 非空**；`screen_run.context_id` 同值；`run_context_v2` 有对应行（screening 7,487 / 100%、monitor 9,215 / 84.23%、unknown 99、backfill 45.63%）。
  - 批次：`daily-0b0d76646d92c6da` 17,061 行 / 8,703 只，`same_day 8,275 / suspected 28 / undetermined 54 / missing 345 / stale 1`，`stale_snapshot_date 0`，`ambiguous 4,694`；`cross_sample-1d01889225323780` 1,415 行 / 12 只 / mismatch 1。
  - 门禁：blocks `[]`（`enhanced_empty` 为合法空榜 warning："已评估 2,706 只、无一入选"）；筛选 universe 8,206 / base 3,077 / formal 105 / locked 7 / 发布 56；阈值冻结 42 条。
  - 锁：fence **2**（同一卷第二次取锁递增，验证 §七.1 的 fencing），owner `625e953a295d:12:e70df43b`，心跳 22:51:10→22:58:14，22:59:24 释放。
- **演练环境缺陷（非产品缺陷，已记入恢复手册）**：`backup.restore()` 以 root 解包 reports，容器以 uid 10001 运行时首次发布报 `[Errno 13] Permission denied: /app/reports/runs/…`（attempt 7 failed）。**恢复后必须 `chown -R 10001:10001 <target>/var <target>/reports`**，之后同一卷复跑即成功（attempt 8）。该现象属恢复流程的操作步骤，不是代码回归；已写入 §9 回滚表与部署报告。

## 8. 最终镜像身份

| 项 | 值 |
| --- | --- |
| tag | `fundana:1.0.2-rc11` |
| image id | `sha256:ca932c0eecec8f3dab714302ca1d9b7feff6b18d212cf6e16a9a4f73d545a3eb` |
| LABEL version | `1.0.2-rc11` |
| LABEL revision | `stage51-rc11` |
| LABEL created | `2026-12-08T22:40:00+08:00` |
| 代码一致性 | 121 个 `fundana/**/*.py` 与工作树 sha256 **全等**（`RC11_IDENTICAL`） |
| 迁移 | 含 0046–0050 |
| 卫生 | 构建期 `hygiene.py --mode image` 通过；无 `/app/.env`、无 audit/、无备份残留 |

## 9. 回滚能力（m06012 §九，已实测）

| 场景 | 实测结果 |
| --- | --- |
| 1.0.1 **读** 0050 库 | 可以：healthz 200（tables 73）、publications/current 200（gen 94）、summary/rankings/coverage/search/schema 全 200；仅 `/health/daily` 503（因演练态存在 blocked 尝试与 2,110 条缺口告警，不是 schema 不兼容） |
| 1.0.1 **写** 0050 库 | 会发布：`daily --force` 461.5s → **generation 95**（`ffe26fd2…`，nav/metric 12-08，committed 22:15:07） |
| 破坏范围 | 该 publication 的 `context_id = NULL`；`screen_run.context_id = ''`；旧镜像不写 `run_context_v2`；12-08 的 `nav_cross_check` 17,085 行 `batch_id` 全 NULL；publication_attempt 增 1 条 committed |
| 回退后再升级 | **不兼容**：rc10 对 gen95 的 run 执行 `publish --allow-republish` → `PublicationBlocked: publication_blocked: validation_context, validation_batch, validation_hard_block` |
| 可靠回退路径 | **状态包恢复**（G1 包 + 迁移前 schema 0045），不是"旧镜像继续跑" |
| 恢复点 / 损失 | 恢复点 = G1 包（gen 94 / nav 12-07 / schema 0045）；损失 = 部署后新采集的净值与新一轮发布（可从数据源重采 + 重新 daily 重建，最多 1 个交易日窗口） |
| 服务恢复时间 | restore 817.6s + 复制/解包已含 + 启动 <30s ≈ **15 分钟**（不含重新采集） |
| 触发条件 | 迁移后 `verify --db` 失败、首轮 daily 出现非预期 block、API 关键接口非 200、发布产物与库不一致 |
| 禁止 | 直接改 generation、删 publication、只改指针、用旧镜像在新库上继续发布、未经新版门禁重发历史运行 |

恢复后的必做一步（演练实测）：`restore()` 以 root 身份解包，容器以 uid `10001` 运行，**必须 `chown -R 10001:10001 <target>/var <target>/reports`**，否则发布阶段报 `[Errno 13] Permission denied`（数据库读写本身也会失败）。

## 10. 部署顺序与停止条件（m06012 §八）

顺序（与旧 readiness 的差异：**先定镜像再迁移**，绝不让旧镜像执行迁移）：

1. 锁定镜像 `fundana:1.0.2-rc11` = `sha256:ca932c0e…`（已核 121 py 全等 + 含 0046–0050）。
2. 记录 config hash `abad5e6704bd73f61e83f1c08fb96bb0a2339076d77bd75fd1cc882292956200` 与全部生产挂载（`fundana-var:/app/var`、`fundana-reports:/app/reports`、`./backups:/backup`）。
3. 停 scheduler 与其他写入入口（scheduler 已于 20:57:23 停止；确认无 daily/一次性容器在跑）。
4. G1 状态包已建立并 verify（完成）。
5. 状态包隔离恢复 + 迁移验证（完成，§7.2/§7.3）。
6. **用 rc11 执行** `docker run --rm --user 0 -v fundana-var:/app/var -v fundana-reports:/app/reports --entrypoint python fundana:1.0.2-rc11 -c "…bootstrap --migrate…"`。
7. 确认生产 `schema_migration` 最新 = `0050_publication_recovery.sql`。
8. `docker compose up -d api` 切到 rc11（compose 里 image 改为 `fundana:1.0.2`，或临时用 `docker run` 指定 rc11），验证 `/api/v1/healthz`、`/publications/current`、`/rankings`、`/universe/coverage`。
9. 确认没有旧版写入任务在跑（`docker ps` 无 1.0.1 容器、无一次性容器）。
10. 启动 scheduler（`docker compose up -d scheduler`）。
11. 首轮 daily **不带 `--force`**（`--source auto` 或 manual），观察 controlled_skip / 发布结果。
12. 记录 21:30、次日 07:30 与后续连续三个交易日的自然调度（`production_acceptance_log.md`）。

停止条件（任一触发即停，保留现场）：`verify --db` 非 ok；首轮 daily 出现非预期 block；发布产物与库不一致；`/api/v1/healthz` 非 200；迁移后表数/行数与 §7.3 基线不符。

维护窗口估算：备份已完成；迁移 2s、启动 + 验证 ≈5 分钟、首轮 daily ≈4–5 分钟 → **总 10–15 分钟**（不含回滚演练）。

## 11. 判定

**GO**。G1–G7 全部满足；生产当前仍为 1.0.1 / 0045（未迁移、未切镜像、未改配置），scheduler 处于停止状态等待按 §10 执行。

## 12. 未完成项（不阻塞上线，明确记录）

1. 21:30 / 次日 07:30 / 连续三个交易日的自然调度：**PENDING**（时间未到，不得模拟）。
2. Docker Desktop 引擎随用户登录启动（F-21）：DEFERRED，"无人值守"不得宣称已验证。
3. 备份外置（NAS/异机）：待用户定目标；当前 `fund/backups/` 在宿主盘。
4. `prune` 保留策略（7 日 / 4 周）只在隔离环境做逻辑测试，生产首轮自动备份后核对。
5. 生产 236 只新基金身份审计、raw 5,729 行实际巡检结果：部署后首轮产出。
6. 完整历史 PIT：季度快照 + 逐日近 6 日，不是完整 PIT；历史日 recomputed 仍 block。

## 13. 部署后最终状态（2026-12-08 23:50 实测）

| 项 | 实测值 |
| --- | --- |
| 生产镜像 | `fundana:1.0.2` → `sha256:83446bf28205a9e4b3b049285a529dded083e3cc810eecaed0ebf967be041821`（LABEL 1.0.2-rc13 / stage51-rc13），api 与 scheduler 同 ID、RestartCount 0、healthy |
| schema | `0050_publication_recovery.sql`（applied 23:00:48），表 73 |
| 最新发布 | generation 95 = `b511f63ff9e74f729561b9dc185439fe`，run `20261208T230542-screen-8d1097`，nav_as_of = metric_as_of = 2026-12-08，status committed，context_id `0e7bf9fc8c729c9ca404e2d7035924b6`（非空） |
| 历史发布可读性 | gen94 `48069f31…`（旧口径，context_id 为 NULL）仍可读，未重发、未改号 |
| 首轮 daily | run `20261208T230138-daily-9c738d`，notes `types=bond force=False trigger=auto`，success，326.6s，无 `--force`、未关门禁、未强制新代号 |
| 覆盖率 | 应披露池 8,228 / 已取得 7,487 / **90.99%**；筛选池 7,487（100%）/ monitor 9,215（84.23%）/ unknown_lifecycle 99 |
| 缺口回补 | 队列 2,098（historical_gap 1,486 / missing_on_as_of 473 / never_nav 139），gave_up 0 |
| 日期异常 | same_day 8,273 / suspected 29 / undetermined 55 / missing 345 / stale 1 / 库内陈旧 0 / 两日同值 4,692；真实异常率 0.98% |
| 门禁 | status warning、blocks `[]`、warnings 7（增强榜合法空榜、forward 未就绪、估值不可用、发布口径陈旧、榜单漂移、换手、DSR） |
| 健康 | `/api/v1/healthz` 200 ok；`/api/v1/health/daily` **200 warn**（warn 仅 gap 2,098 与 raw_evidence 488 缺失） |
| 接口 | healthz / health/daily / funds/{code} / rankings / publications/current / report/current / research/shadow_rank / universe/coverage / operations/status / api-health 全部 200 |
| 自动备份 | `20261208T230705-daily` 7,661,597,335B / 22m4s / verify ok / reports generation 95 与库一致 |
| 部署后新增修复 | F-28（长任务期间心跳停摆 → `/health/daily` 503，rc12 修）；F-29（备份对 7.6GB 副本重复整份 sha256，OPEN 性能项） |
| 仍为 PENDING | 21:30 / 次日 07:30 / 连续三个真实交易日（时间未到，不模拟）；备份外置目标；`prune` 生产首轮核对 |

判定维持 **GO（已执行）**：G1–G7 全部满足并留证；部署与首轮发布有真实产物；剩余项均为时间未到或策略待决，不构成阻断。
**不得**把本节状态表述为「连续交易日验收通过」——那是 `production_acceptance_log.md` 的后续工作。
