# 第五阶段修复报告（stage5_repair_report）

生成时间：2026-12-08 16:55（Asia/Shanghai）
范围：m04639 批准的 A–E 批修复。**只读生产；所有改动在工作树；未部署、未迁移生产库、未改生产 publication/指针。**
回归基线：`python -m unittest discover -s tests -t .` → **1028 tests OK（skipped=11）**，203.0s（最终数；备份一致性校验 + 调度来源标记补测后从 1024 增至 1028）。
候选镜像：`fundana:1.0.2-rc2` = `sha256:19aa90b1…`（镜像内 121 个 `fundana/**/*.py` 与工作树 sha256 全等）。

## 0. 变更总览

| 类别 | 文件 | 行数 | 说明 |
| --- | --- | --- | --- |
| 新增迁移 | `fundana/migrations/0046_run_snapshot_immutable.sql` | 106 | 快照/批次/锁/legacy 回填 |
| | `0047_threshold_freeze_meta.sql` | 13 | freeze 状态落库 |
| | `0048_pool_gap_enrichment.sql` | 28 | 三池字段 + 缺口队列增强 |
| | `0049_raw_evidence_gap.sql` | 37 | raw 证据巡检表 |
| | `0050_publication_recovery.sql` | 26 | 向前重发审计表 |
| 新增模块 | `fundana/universe.py` | 369 | 三池口径与覆盖率报告 |
| | `fundana/lock.py` | 227 | 跨进程互斥（DB 锁 + 心跳 + 过期接管） |
| | `fundana/backup.py` | 338 | 卷外一致性备份 / 校验 / 恢复 / 保留 |
| | `fundana/publish/recovery.py` | 217 | 向前重发与历史指纹 |
| | `fundana/audit/raw_evidence.py` | 163 | raw 证据巡检与合法重取 |
| | `fundana/metrics/pit.py` | 144 | PIT 指标证据分级 |
| | `deploy/docker/hygiene.py` | 161 | 构建期/镜像卫生门禁 |
| 重写/改造 | `fundana/runcontext.py` | 504 | 不可变上下文（v2） |
| | `fundana/validate/cross.py` | 900 | 批次化 + date_class + vendor |
| | `fundana/publish/gate.py` | 1355 | 本轮证据 + 三池 + PIT |
| | `fundana/publish/guard.py` | 228 | 正式榜空榜判据 |
| | `fundana/publish/emptycheck.py` | 209 | `formal_only` 分类 |
| | `fundana/screen/engine.py` | 2399 | 阈值可用性 / 冻结绑定 / 毒化防御 |
| | `fundana/ops_health.py` | 699 | 缺口发现 + 健康页口径统一 |
| | `fundana/daily.py` | 683 | 互斥 + 批次 + 上下文关联 + 可测性 |
| 新增测试 | `tests/test_batch_b.py`…`test_daily_no_force.py` 8 个文件 | 1,968 行 | 103 项新用例 |

## 1. A 批：运行上下文与发布门禁

### F-01 门禁读错日期（P1）— FIXED
**缺陷**：`gate.py` 用 `screen_run.nav_as_of`（12-07）去 `summarize`，`check_daily` 写的是本轮业务日（12-08）；当日 17,062 行校验记录一条没进门禁，gate 打印"同日可比 24 行、不一致 0.00%"。
**修复**：
- `validation_batch` 表（0046）记录 `batch_id/run_id/screen_run_id/business_date/nav_as_of/kind/status/rows/started_at/finished_at`；
- `cross.ensure_batch/finish_batch/auto_batch_id/batch_for_run/attach_batch_screen_run`：批次由 `kind+sha1(kind|bd|run_id)` 生成，screen 成功后回填 screen_run_id；
- `gate.evaluate` 新增 `validation_context`（运行必须有不快照、`ctx.nav_as_of` 必须等于 `run.nav_as_of`）与 `validation_batch`（缺批次 / 业务日不符 / 净值日不符 / `status!='completed'` / `rows<=0` 一律 block）；
- `summarize` 只按 `batch_id` 汇总，不再按业务日猜；跨源同理走 `cross_sample` 批次。
**验证**：`tests/test_batch_a.py`；事故行回放 `guard.precheck` 得 `as_of_mismatch` + `empty_boards` 双 block；旧口径查询在 12-07 上 total=0（证伪"24 行"）。

### F-02 soft 吞掉日期异常（P1）— FIXED
**缺陷**：`check_daily` 里 soft 分支排在日期判定之前，3,133 条"数值精确等于 12-07 净值却标成 12-04"的行被软容差吸收；`date_issue` 报 1.94%，真实 37.94%。
**修复**：重排为 `pass → alt_hits（数值精确落在另一交易日，硬证据）→ soft → latest_v 命中（疑似）`；新增 `date_class` 九分类（same_day / date_shift_confirmed / date_shift_suspected / stale / undetermined / date_lag / missing / legacy / period_return），`soft` 只保留"同日、容差内"的含义。
**验证**：真实回放逐只矩阵 —— soft 3,136 → 3,133 改判 `date_shift_confirmed`、3 条仍 soft；`date_issue 3,302/8,703 = 37.94%`。`tests/test_validation_batch.py::DateClassTest` 覆盖"soft 命中另一日必须 confirmed"。

### F-03 run_context 不可变（P1）— FIXED
**缺陷**：旧表主键 `business_date`，`INSERT OR REPLACE` + `universe_scope` 先 DELETE 再写；同日第二次运行把第一次的 `screen_run_id` 抹成 NULL，失败轮还能顶替 `latest()`。
**修复**：新增 `run_context_v2(context_id PK, run_id UNIQUE, …)` 与 `universe_scope_v2(context_id, fcode, …)`，只 INSERT 不 REPLACE；`link_context` 拒绝对已绑定到别的 run 的上下文再绑定；`mark_status` 让 `published/failed/abandoned` 成为终态不可改写；`set_metric_as_of` 只能写一次；`publication` 增 `context_id`，`latest_published` 按 committed publication 精确定位上下文；`daily` 里 `as_of = ctx["nav_as_of"]`（删掉 `or nav_date`），为空直接 failed 退出。
**验证**：`tests/test_run_snapshot.py` 9 项覆盖第四阶段 S1–S8；旧表保留供核对，不再作发布事实。

### F-04 有效净值日双口径（P1）— FIXED
**缺陷**：健康页用"全活跃基金"分母（88.5%），发布门禁用"筛选池"分母（92.6%）；`nav_as_of` 缺失时 `or nav_date` 造出一个并不存在的有效净值日。
**修复**：`universe.coverage_report` 同时给出 monitor / should_disclose / screening 三池覆盖率、`effective_date`、`current` 当天覆盖、`new_funds` 补全率、`excluded.by_reason`、`conflicts`；门禁与健康页都读同一份报告；删除 `or biz` / `or nav_date` 回退（gate 的 `stale_publication` 也改为缺 `nav_as_of` 即 block）。
**验证**：`tests/test_batch_c.py::HealthPoolTest`（健康页与门禁同分母、`ctx_vs_recomputed` 冲突升 warn）；`test_run_snapshot.py::S8`（无有效净值日时 `nav_as_of is None`）。

### F-05 236 只新基金被永久排除（P1）— FIXED
**缺陷**：`last_nav IS NULL` 且无 `estab_date` 的基金被判 `no_nav_never` 后既不在分母也不入队，覆盖率因此虚高。
**修复**：`universe.classify` 让 `no_nav_never`（宽限期满仍无净值）**进入应披露分母**；`estab_date` 缺失且从无净值 → `unknown_lifecycle`，同样进分母、单列统计，并产出冲突码 `unknown_lifecycle_in_denominator: N 只…已计入应披露分母，需补全档案`；`discover_gaps` 的 `never_nav` 扫描把这类基金灌进缺口队列。
**验证**：`test_batch_c.py::ThreePoolTest`（`estab=NULL` 计入分母、`disclosure_expected="unknown"`）、`DiscoverGapsTest`（`never_nav` 两只含 `estab=NULL`）。

### F-06 缺口队列盲区（P1）— FIXED
**缺陷**：只在整交易日覆盖 <50% 时才发现缺口；必须有前后净值才算缺口；从无净值的新基金永不入队；`gave_up` 被当作"已解决"。
**修复**：`ops_health.discover_gaps` 三类扫描（当日缺 / 历史单日缺 / 从未有净值），`nav_gap_queue` 增 `reason/priority/next_attempt_at/gave_up_at/context_id`（0048），`mark_gap` 加退避（60min×2^(n-1)，上限 1440min）与 `max_attempts`，`gap_stats` 让 `gave_up` 仍计入 `open` 并单列。
**验证**：`test_batch_c.py::DiscoverGapsTest`（90% 覆盖下仍发现缺口、优先级 base_pass=1 其余 5、重跑不重置 attempts、退避窗口、`gave_up` 仍在 open）。

### F-11 daily 无互斥（P1）— FIXED
**缺陷**：调度器、CLI、一次性容器可同时跑同一业务日，SQLite `busy_timeout` 挡不住逻辑并发。
**修复**：`fundana/lock.py`：`daily_lock` 单行抢占（`ON CONFLICT … WHERE released_at IS NOT NULL OR heartbeat 过期`）、30s 心跳守护线程、失锁置 `lost`、`daily_lock_event` 审计 `acquired/stolen/released/lost`；`daily.run` 变包装器，抢不到锁返回 `{"status":"locked_out"}` 且**不建 run 行**。
**验证**：`tests/test_daily_lock.py` 6 项（并发、异常释放、2h 残留锁被 steal、别宿主新鲜心跳挡住、长任务不被误回收）+ `tests/test_batch_e.py::LockTest` 7 项。

### F-19 跨源统计细节（P2）— FIXED
**缺陷**：`_check_id` 不含批次 → 跨批次互相 REPLACE；`pair_kind` 只比 source 名 → 蛋卷失败降级 `em_lsjz` 仍标"独立跨源"；`check_sample` 无 DELETE → 同日重跑双计；`missing` 不进统计；`basis=NULL` 历史行被当同日通过，把 100% 通过率算在只剩成功交集的分母上。
**修复**：`_check_id` 追加 `batch_id`；`pair_kind_of` 按供应商（`VENDORS` 映射）判定；`check_sample` 写前 DELETE 本批、取不到第二源写 `missing_b/missing` 行；`summarize` 按批次过滤、`legacy` 行只计数不进分母、`comparable` 必须 `date_class='same_day'`。
**验证**：`test_validation_batch.py`（两轮互不覆盖、`em_pzd vs em_lsjz=same_source`、降级后 `cross_source.comparable=0`、`missing_b` 重跑不双计）；迁移后 legacy 398,916 行全部不进分母。

## 2. B 批：筛选正确性

### F-07 阈值可用性（P1）— FIXED
**缺陷**：`usable_thresholds` 扫 11 个键，只要有一个非空就判"可用"（`composite_floor=62.0` 恒非空 → 永远可用）；7 条必要阈值全 NULL 时 `k=5` 把缺项当"没达标"静默吞掉。
**修复**：`REQUIRED_THRESHOLD_KEYS` 7 项（composite_min / annual_min_pct / sharpe_min / sortino_min / calmar_min / non_negative_min_pct / fee_max_pct）；`threshold_availability` 只有 7 项全在才 `usable`；`dynamic_gate` 先看 `threshold_missing/threshold_unavailable`，不在 `allow_missing` 里直接判不通过并记 `threshold_unavailable:<dim>`；`_meta.missing_dims` 列出缺失维度。
**验证**：`test_batch_b.py::TestThresholdAvailability`（全 NULL / 部分 NULL / 低样本 / 计算失败四种）；`tests/test_screen.py` 106 项联动通过。

### F-12 guard 空榜盲区（P2）— FIXED
**缺陷**：只有 8 个榜全空才调 `emptycheck`；`base_pass=0 / formal=0` 但观察榜 100 只 → `ok=True`；`formal=0` 由锁定榜结转 12 只同样放行。
**修复**：`guard.precheck` 改为 `formal_total==0` 即调 `emptycheck.classify(formal_only=True)`；单个正式榜为 0 记 warning `formal_board_empty[board]`；返回 `formal_counts/formal_total`。
**验证**：`test_batch_b.py::TestFormalBoardBlindSpot` 7 项（S4/S5/全空/正常/单榜空/running/lookahead）；事故行真实回放 `formal=0 → ok=False`。

### F-15 冻结阈值不落库 / 配置错配（P2）— FIXED
**缺陷**：空母体时 `freeze_skipped='empty_mother'` 只写日志；`batch_id` 不含 `config_hash`，同日换配置会读到上一套分位线；`freeze` 不更新 `config_hash`。
**修复**：0047 增 `freeze_status/freeze_detail_json`；`record_freeze_skipped` 把跳过原因落库；`resolve_batch_id` 在配置不一致时改用 `<base>-c<config_hash[:8]>`，历史批次不改名；`load_frozen(config_hash=…)` 指纹不符即当没有冻结。
**验证**：`test_batch_b.py::TestBatchConfigBinding`。

## 3. C 批：池口径、覆盖率、缺口

（F-04/F-05/F-06 见 §1；本批另修健康页口径与三处第四阶段统计矛盾。）

### F-16 健康页双口径不告警（P2）— FIXED
**修复**：`ops_health._nav_block` 整段重写：优先用 `latest_published` 的上下文，重算三池报告，输出 `min_coverage_pct / pools{should_disclose,screening,monitor} / excluded / new_funds / conflicts / by_date`；`ctx_vs_recomputed`（差 >0.5pp）升 warn，`denominator_gap`、`unknown_lifecycle_in_denominator` 只展示不告警（避免常年 warn）；新增 `cross_source` 与 `raw_evidence` 块。
**验证**：`test_batch_c.py::HealthPoolTest`、`test_ops_health.py` 47 项。

### 第四阶段统计矛盾（文档）— FIXED
- `remaining_findings.md`：P1 由"10 项"改为 **11 项**（F-01…F-11），带校正说明；
- `data_quality_validation.md`：`8,088/9,215` 改称"**成员纳入比例（不是净值覆盖率）**"，注明分子是 `reason='included'` 的成员数；
- 同文件"纳入后是否再破 90%：会"改为"**不会**"：`(7,494+269)/8,367 = 92.78%`；
- 文末追加「附录 B：统计口径校正」三行表 + 依据 + 未改动部分说明。

## 4. D 批：PIT 与 raw 证据

### F-08 无 PIT（P1）— FIXED
**缺陷**：`fund_metric` 主键不含 `as_of`，读端无时点过滤，历史筛选会用到事后才有的指标。
**修复**：`fundana/metrics/pit.py` 四级证据（`snapshot` > `daily` > `recomputed` > `none`），`load_as_of` 优先 `fund_metric_snapshot`、再 `fund_metric_daily`，`load_latest` 剔除 `end_date>as_of` 并计 `lookahead`；`gate` 新增 `pit_provenance` check：历史业务日只有 `recomputed` → **block**，当日 → warn（recomputed 明确标为"事后重算"，不冒充历史快照）。
**验证**：`test_batch_d.py`（lookahead 剔除、recomputed 标注、历史日 block）。

### F-10 raw 原始证据缺失（P1）— FIXED（原始对象永久缺失，无法恢复）
**缺陷**：5,729 行抓取记录无对应对象，其中 5,272 行仍标 `last_status=ok`。
**修复**：0049 建 `raw_evidence_gap`/`raw_refetch_log`；`audit/raw_evidence.scan` 区分 `external_file`（`raw_dir/<sha[:2]>/<sha>.gz` 存在）与 `missing`；`refetch_missing` 用 `Fetcher.get(force=True, allow_cache=False)` 重取，**新响应生成新 sha、新时间戳、新 fetch_log**，旧 sha 行标 `recovered` + `refetched_sha`，绝不改写旧 sha；daily 新增 `raw_evidence` 阶段；健康页加 `raw_evidence` 块。
**验证**：`test_batch_d.py::RawEvidenceTest`（外部文件识别、missing 落库、重取写新身份、状态不被覆盖）。

## 5. E 批：运维、备份、恢复

### F-09 备份同卷、无自动（P1）— FIXED
**修复**：`fundana/backup.py`（在线 `sqlite3.backup` + `journal_mode=DELETE` + `quick_check`；reports tar.gz；三份配置；manifest 含 sha256/大小/DB 事实/镜像版本；`verify` 逐文件校验；`restore` 到指定目录并返回 `restore_s/db_copy_s/reports_extract_s/recovery_point`；`prune_old` 每日 7 份 + 每周 4 份）；`compose.yaml` 新增 `backups/` 卷与 `backup` 一次性服务；`deploy/docker/scheduler.py` 在 daily 成功后自动备份并带 `last_backup_at/last_backup_exit` 心跳与三条健康判据；`cli backup` 增 `--verify/--restore/--latest/--prune`。
**关键修正**：manifest 的 DB 事实改为读**备份副本**（此前读活库，备份期间迁移会把 schema 写成 0050 而副本是 0043）。
**验证**：`test_batch_e.py::BackupTest` 7 项 + `SchedulerBackupTest` 4 项；真实规模演练见 `stage5_backup_restore_report.md`。

### F-13 verify 盲区（P2）— FIXED
**修复**：`publish/verify.verify_db` 做五方比对（指针 → revision → validated.json → publication_state.json → DB publication），问题码 13 种（`pointer_vs_state/pointer_points_elsewhere/db_vs_pointer/generation_mismatch/revision_path_mismatch/run_mismatch/count_mismatch[board]` 等）；`cli verify --db` 同时校验文件与 DB。
**验证**：`test_batch_e.py::VerifyDbTest` 4 项（干净通过 / 指针错位 / generation 不一致 / 榜数不符）；第四阶段 R3 那些"只改指针"的手法现在全部报错。

### F-14 无官方回滚（P2）— FIXED
**修复**：`publish/recovery.py`：`history_fingerprint`（publication 全行 sha256）+ `_diff_history`（旧行必须是新行子集、最多新增 1 行、generation 必须递增，否则 `history_rows_removed_or_modified / history_rows_added_too_many / history_generation_reused`）；`forward_republish` 依次 `build → compare → commit`，前后各取一次指纹，结果写 `publication_recovery`；`dry_run` 会删临时 revision；`expected_from_backup` 支持"以备份为期望值"；`cli republish --run-id … [--dry-run|--expect-backup]`。
**验证**：`test_batch_e.py::RecoveryTest` 7 项（删行/改号被拒、向前追加合法、重用 generation 被拒、compare drift、两个 expected 来源）。

### F-17 镜像卫生（P2）— FIXED
**修复**：`deploy/docker/hygiene.py`（`context/image/dockerfile` 三模式）：禁入名单（`.env`/`id_rsa`/`*.pem/*.key/*.p12/*.pfx/*.db/*.sqlite*/`、`audit/`/`backup/`/`.git`…）+ 5 条密钥模式 + Dockerfile 必须有 OCI label 与 `ARG GIT_SHA/BUILD_VERSION`；`.dockerignore` 补 `.env*`、`backups/`、`audit/`、`tx_sh*.json`；Dockerfile 加 `ARG`+`LABEL` 块与 `RUN python deploy/docker/hygiene.py --mode image --root /app` 构建期门禁。
**验证**：构建期门禁真实拦截过一次（`forbidden_suffix_in_image: backups/drill/…/fundana.db`）；最终镜像 LABEL 齐全、构建上下文文件数 831→326、镜像内 121 个 py 与工作树全等。**镜像内 `.env` 已不在上下文内**；生产容器残留的 `/app/.env` 只在当时那份镜像里，需在部署时确认（见 readiness）。
**凭据排查**：`fund/.env` 只含 `FUNDANA_BIND/FUNDANA_PORT`，无第三方密钥；代码库无硬编码 token（`hygiene.py` 的 5 条模式扫描 context 通过）。因此**未发现需要轮换的凭据**；若部署镜像里仍有旧 `.env`，随新镜像替换即消失。

### F-20 跨源长期无独立样本（P2）— FIXED（配置未改，按用户指示）
**修复**：`cross.coverage_alarm(conn, cfg, days=7, min_comparable=20)`：7 天内 `cross_source` 可比样本 <20 或 0 天 → warn（区分 `require_cross_source=true` 会阻断 / `false` 仅告警）；健康页 `cross_source` 块常驻。**`require_cross_source` 保持原值未动。**

### F-18 文档矛盾（P2）— FIXED
见 §3 末；另在 `implementation_plan.md`/`core_repair_*.md` 已有的「附录 A」之外，本轮未再改动历史文档正文。

### F-21 Docker Desktop 依赖登录（P3）— DEFERRED
属基础设施，不在本阶段代码范围。事实：引擎随用户登录启动；无人登录场景需 Windows 服务或 WSL2 systemd，需单独决策与提权。

### F-22 同日重跑沿用旧阈值线（P3）— FIXED
由 `resolve_batch_id` + `load_frozen(config_hash)` 覆盖（同 F-15）；历史 4 个毒化批次不再被加载。

### F-23 历史毒化行（P3）— FIXED（运行时不可再被误用；历史行保留未删）
三重防御：`load_frozen` 全局 enter 全 NULL → 当"没有冻结"回退实时估计；全 NULL 的风格 scope → 回退全局；`config_hash` 不符 → 不加载。配合 `threshold_availability` 阻断"空母体固化"。

### §七 运维九项对照（E 批内逐条落地）

| 用户要求 | 落点 | 证据 |
| --- | --- | --- |
| 1 卷外一致性备份 + 自动 | `backup.py` + scheduler `FUNDANA_BACKUP_DIR` | 一致体备份 21m40s / `reports.consistent_with_db=true` |
| 2 完整性检查 + 保留策略 | `verify()` 逐文件 sha256 + `prune_old` 7 日/4 周 | `verify ok=true`；`BackupTest` prune 用例 |
| 3 恢复演练与文档 | `restore()` + `stage5_backup_restore_report.md` | 770.6s 恢复、`startable=true`、`verify --db ok=true` |
| 4 DB/publication/revision/state/pointer 联合验证 | `verify.verify_db` | `VerifyDbTest` 4 项；错配体被 `run_mismatch` 拦住 |
| 5 向前重发与状态恢复 | `publish/recovery.py` | `RecoveryTest` 7 项；`publication_recovery` 留审计 |
| 6 调度来源标记 | `daily --source` + `run.notes trigger=` + scheduler 固定传 `auto` | `test_daily_lock.test_source_is_passed_through`、`SchedulerBackupTest.test_daily_argv_marks_auto_trigger` |
| 7 五类健康独立状态 | `ops_health.snapshot` 返回 `run/nav/publish/scheduler/gap/cross_source/raw_evidence` 块 | `test_ops_health` 覆盖；块内 status 各自独立 |
| 8 镜像构建标识/配置指纹 | Dockerfile `ARG GIT_SHA/BUILD_VERSION/BUILD_DATE` + OCI LABEL + manifest 记 `image/image_id/config_hash` | 镜像 `org.opencontainers.image.revision=stage5-rc5` |
| 9 镜像卫生与敏感信息 | `hygiene.py` 三模式 + 构建期门禁 | 真实拦截过；`.env` 不含真实凭据（仅 BIND/PORT） |

## 6. 未做（明确不在本阶段）
- 生产库迁移、生产镜像切换、生产配置变更、强制重发 generation 94：**均未执行**，等批准。
- EM-03 盘中估值、主动债基自建估值、新增外部数据源、榜单策略改造：维持冻结。
- 两层宇宙统一、新锐榜补门经理门：未动（第四阶段已标为可选方向）。

## 7. 验收口径说明
- 测试数量不作为验收标准；每条 FIXED 都附了"哪个测试/哪次真实回放证明了它"。
- 未新增无理由 skip：本轮 skipped=11 与第三阶段完全相同（zstd 命令行相关，环境缺失）。
- 原始证据未伪造：raw 重取生成新 sha；gen94 回放只读生产，写的是隔离卷。

---

## 附录 S5.1：Stage 5.1 最终状态校正（2026-12-08 22:55 追加）

本文件正文是 Stage 5 交付时的记录，下列数字已被 Stage 5.1 覆盖，阅读时以本附录为准：

| 项 | 正文（Stage 5） | 最终状态（Stage 5.1） |
| --- | --- | --- |
| 最终候选镜像 | `fundana:1.0.2-rc5` `sha256:6929822e…` | **`fundana:1.0.2-rc11` `sha256:ca932c0eecec8f3dab714302ca1d9b7feff6b18d212cf6e16a9a4f73d545a3eb`** |
| 全量回归 | 1,028 项 OK（skipped 11），203.0s | **1,044 收集 / 11 跳过 / 1,033 执行全 OK**（193.587s）；镜像内 1,044 / 12 跳过 / 1,032 全 OK |
| 新增缺陷 | — | **F-24 采集 upsert 漏 `nav_date_md`、F-25 日期证据分级、F-26 `publication.context_id`、F-27 心跳第二连接致 WAL 快照失效**（累计 27 项：FIXED 26 / DEFERRED 1） |
| 日期异常率 | 37.94%（3,302/8,703） | **0.98%（85/8,703）**；37.608%（3,273/8,703）是 F-24 修复前的口径，根因是我方写旧日期，不是供应商错位 |
| 备份耗时 | 22m2s（错配体）/ 21m40s（一致体） | 生产 G1 状态包 **23m7.5s / 7,621,335,629B**（`verify ok=true`） |
| 迁移验证 | 0043→0050 | 另有**真实生产 0045→0050**：2.06s、幂等、quick_check ok、行数不变、`verify --db ok=true` |
| 发布能力证据 | 仅回放 | **隔离真实数据无 `--force` 端到端发布 gen 95**（250.3s，门禁 blocks=[]） |
| 结论 | CONDITIONAL GO | **GO**（G1–G7 全通过，见 `stage5_final_readiness.md`） |

另：`FIXED` 只表示"代码已改 + 隔离验证通过"，不代表生产已生效；三态记录见 `findings_closure_matrix.md`。

