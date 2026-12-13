# Changelog

本文件记录**软件版本**（镜像 `fundana:X.Y.Z` 与 Git tag `vX.Y.Z`）的可观察变更。
开发审计的"阶段"（Stage 6.x）不是软件版本，两者的对应关系见每条版本末尾的追溯行。

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)；版本号遵循语义化版本。
每条版本的"验证"只写实际执行过的检查，未执行的一律标 PENDING。

## [1.0.29] - 2026-12-13

### Fixed
- **F-111 健康与告警语义**：`ops_health._run_block` 改为分类驱动——最近一轮只取 `mode='daily'`，
  gate 拦截/受控跳过不再算 fail、abandoned 与看门狗超时算 fail、超长运行按 2×max_run_minutes 判级；
  `_stall_block` 的 BUSY/PENDING 不再切断连续计数；新增 `status_effective` 统一
  `checks.run` 与 `technical.last_run_outcome` 的口径，两者不一致时抬到 warn 并写 problem；
  `/api/v1/health/daily` 的 503 判据改用 `status_effective` 并输出可读原因。
- **F-111 告警计数**：`publish/gate.py` 的 gate 结果新增 `blocking_count`/`warning_count`/
  `blocking_codes`/`warning_codes`，`health` 的 `publish` 块不再只给一句 status。
- **F-111 证据等级门限**：`strategy_evidence.evidence_level` 用 `ACCEPTANCE["min_matured_cohorts"]`
  （=2）判定，不再「有 1 个成熟队列就是 LEVEL_2」；同时把 `matured_cohorts`（distinct 队列数）
  与 `matured_observations`（行数）分开命名，旧字段把行数当队列数，语义放大 200 倍。

- **F-94 交付闸（影子对照后加）**：`metrics/totalreturn.load_events` 增加两道闸——
  ① 缩放报价基金（`unit_nav/acc_nav` 中位比不在 0.75–1.5）的现金分红一律不采信，
  因为 `Δacc−Δnav` 在这类基金上等于 `(scale−1)·Δnav`，每次下跌都会伪造一笔分红；
  ② 同日 split + dividend 以拆分为准。没有这两道闸时影子对照显示 26 只基金被改错、
  511380 的 365d 收益从 −10.18% 虚增到 +102.61%。被闸掉的事件数写入
  `undefined_reasons`（`ignored_scaled_dividends` / `ignored_split_dividends`）。

### Added
- `GET /api/v1/forward/cohorts`：只读列出前瞻队列与其观测计数，供前端与审计共用。
- `tests/test_stage617_f111.py`（17 项）覆盖上述分类、停滞、生效状态、gate 计数、证据命名与路由。

### Verified
- 宿主全量回归 1,809 tests（skipped 12）；镜像内同数。
- 生产验证：部署后 `/api/v1/health/daily` 的 `status_effective`、`checks.publish.blocking_count`、
  `/api/v1/strategy/evidence` 的 `matured_cohorts` 三处取真值。

## [1.0.28] - 2026-12-12

### Added
- **覆盖率证据投影（F-99）**：迁移 0067_projection_and_identity.sql 新增
  `screen_run_coverage_projection` 台账。publish/commit.py 在写 publication 的同一事务里
  把 coverage_as_of / coverage_evidence_id / coverage_pct 投影回 screen_run，写之前先做
  七项一致性校验（证据 id、上下文一致、nav_as_of 一致、百分比非空、分母求和一致、分母非空）。
  校验失败不写三列但**一定**记台账（含 provenance），因此「screen_run 三列 NULL」不会再无声无息。
  历史空行用 `coverage-project` 受控补齐：只补 NULL、按冻结 evidence 重算 id 比对，标 derived_backfill。
- **发布口径与当前候选口径并列（F-100）**：/api/v1/health 的 nav 段新增 coverage 块，
  同时给出 published（冻结上下文）与 current_candidate（按发布业务日重算）两个百分比与分母，
  并逐只列出成员 added/removed 及原因。旧的 0.5pp 容差判断已删除：成员漂移 >=50 只或
  百分数差 >=1pp 直接升级 warn。
- **成立日核验（F-83/F-103，D-105 方案 B）**：未来成立日必须有出处（`estab_source`/`estab_verified_at`）
  才移出应披露池，否则先进池并标 `estab_future_unverified` / unknown_lifecycle，
  避免供应商占位成立日（例如 2027-01-01 一批 19 只）抬高覆盖率。
  CLI：`estab-verify --list | --code 代码 --evidence "公告出处" [--source official|announcement|verified]`。
- **恢复点内容身份（F-101）**：point_id 改为包内容指纹（manifest 产物 name|bytes|sha256 + generation
  + schema），路径哈希降级为 legacy 别名；同包异路径写 `recovery_point_alias`，不再产生重复点，
  也不删除任何历史台账行。
- **备份在途保护（F-102）**：`IN_FLIGHT.json` 标记 + 心跳 + 原子 manifest + 互斥锁
  （`.backup.lock`）+ `backup.sweep`。中断包可被标 `INTERRUPTED`，`state_of()` 区分
  missing/complete/invalid/failed/interrupted/in_flight/partial/empty 八态；
  同一输出根目录并发备份直接拒绝（exit 4）而不是互相覆盖。

### Verification
- 宿主全量：`PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m unittest discover -s tests -t .`
  → **1,766 tests OK（skipped 12）/ 192.7s**；`python -m compileall -q fundana` 与
  `scripts/check_ui_contract.py` 全通过。
- 镜像内全量与生产验证：PENDING（本条目在构建与部署前写入，交付时补记）。

### Traceability
- Stage 6.16 P0 工作包（F-99/F-100/F-83/F-101/F-102）；对应报告
  `audit/reports/current/audit_report.md` 第 25 节。
## [1.0.27] - 2026-12-12

### Added
- **公司行为缺失发现队列（F-94）**：迁移 0066_corporate_action_gap.sql +
  fundana/actiongap.py。净值序列里出现「累计净值跳升但事件表无记录」（分红）、
  「单位净值腰斩而累计净值不动」（折算/拆分）的基金日，现在会进入
  corporate_action_gap 工单队列，附原始值、单位、来源、可用时刻、优先级与
  attempts；状态机 detected → confirmed_event / amount_unknown / conflict /
  not_event / insufficient_evidence → resolved，变更 append-only 写
  corporate_action_gap_revision。队列内金额只是核对线索，不参与正式收益。
  CLI：fundana action-gap [--dry-run | --resolve GAP_ID --status ...]。
- **技术健康与业务健康分离（F-96）**：fundana/health.py 四层判据
  （success / controlled_skip / busy / failed）。门禁拦截、无新有效日、等待披露
  不再算技术故障，但仍计入业务阻断窗口；心跳新增 last_outcome 等字段，
  容器 healthcheck 以分层结论判死。
- **到期风险视图（F-83）**：coverage_policy.summarize() 输出 due_risk：
  宽限到期（first_seen+31 天）、有成立日却零净值的应披露基金、未来成立日、
  未知披露计数。

### Fixed
- **基金详情债券持仓跨报告期相加（P0）**：server.py::_holdings_block 绑定单一
  报告期（优先已到披露日的最新季），返回 holding_meta（报告期、披露期限、
  是否已披露、单季合计、是否超净值、是否与发布冻结口径一致）；前端环图中心
  显示报告期与单季合计，>100% 如实标注不截断。生产 472007 由 2021.95% 修正为
  44.75%（2026Q3、5 条）。
- **池日期回退最新上下文（F-84/F-92）**：datasets 的池按
  publication.context_id 绑定，缺失即 unbound；另设 pool_candidate 标注
  未发布候选。质量页净值年龄改用发布净值日口径，概览数据集计数不再把
  非 ok 状态一律算异常。
- **成立日只在供应商快照里（F-83）**：navcadence.load_meta 用
  src_jbgk_profile 兜底并记录 estab_source；238 只基金的 90 天成立宽限
  恢复生效，24 只未来成立日不再计入到期分母。

### Changed
- **晚间窗口 21:30 → 22:50**（F-95 取证）：主源批量文件在 21:30 时尚未更新
  （pingzhongdata 文件头注释 22:51:50），21:30 采集会稳定丢掉当日约 160 只基金，
  占 12-11 到期缺口的 45%。07:30 盘前窗口不变。
- 到期分母进入日口径写死为 **first_seen+31**（first_seen+30 当天仍 pending），
  2027-01-07 增量为 0，真实台阶是 2027-01-08（+251 只）。
- 无 API 破坏性变化；新增迁移 0066（low，纯新增表）。

### 验证
- 宿主全量回归 1,730 tests / skipped 12 / OK（186.5s）。
- 生产口径复算：12-11 due 8,020/8,374=95.77%；2027-01-08 due 8,724（+251）。
- 缺口分解：354 = 采集时点 160 + 场内 ETF 源 53 + 证据规则 43 + 幻影份额 32；
  回补采集时点即 97.68%。
- 队列探针（生产只读、258 只候选、60 天）：46 条 acc_divergence、39 只基金。
- 调度窗口单一来源测试：config/app.yaml scheduler.at == scheduler.DEFAULT_AT。

### 追溯
- 镜像 fundana:1.0.27；schema 0066；契约 fundana-risk-2026.12.1；Stage 6.15。

## [1.0.26] - 2026-12-11

### Fixed
- **覆盖门禁拦截不再记 failed**：`fundana/daily.py::policy_block_outcome`。runcontext 在
  覆盖政策不合格时清空 `nav_as_of`，daily 落进 `not as_of` 分支后，原先只看
  `pending_disclosure_decision.defer`，于是把"采集已完成、当日数据不满足发布资格"
  记成 `failed`（exit 1）。2026-12-11 21:30 的窗口就是这样被记成失败：due
  8,020/8,374 = 95.77% < 97%，而全量 92.78% 是近期最高。现在按 `controlled_skip`
  + `coverage_below_publish_threshold` 记账，失败只留给真正的异常。

### Changed
- 无 API/契约/schema 变化；无迁移。

### 验证
- `tests/test_stage614_policy_skip.py` 4 例（无拦截、政策拦截、仅旧线拦截、拦截分支先于 failed）。
- 宿主与镜像全量回归 1,695 tests / skipped 12 / OK。

### 追溯
- 镜像 `fundana:1.0.26`；schema 0065；契约 `fundana-risk-2026.12.1`；Stage 6.14。

## [1.0.25] - 2026-12-11

### Fixed
- **生命周期分类补成立日来源（§5.3 / F-83）**：`fundana/lifecycle_state.py::classify` 在
  `fund.estab_date` 为空时回退到 `src_jbgk_profile` 的最新非空 `estab_date`，并在 `evidence`
  里记 `estab_source`。此前 314 只 2026-11/12 新成立基金被判 `UNKNOWN/NOT_CHECKED`，
  现在按真实成立日归为 `UNKNOWN/NO_VENDOR_NAV_SERIES`（有成立日、无净值序列）或
  `NOT_EFFECTIVE`（成立日在未来），两者都不进到期分母。
  缺 `src_jbgk_profile` 表的老库容错为不补（`except sqlite3.Error`）。

### Changed
- 无 API/契约/schema 变化；本轮无迁移。

### 验证
- `tests/test_stage614_lifecycle_estab.py` 5 例（jbgk 补缺、fund 优先、取最新、空串不覆盖、缺表容错）。
- 宿主与镜像全量回归 1,691 tests / skipped 12 / OK。
- 生产回填：`collect --domain profile --codes <314>` → 285/285 ok；`lifecycle-sync` →
  NOT_CHECKED 314→72、NO_VENDOR_NAV_SERIES 40→230、NOT_EFFECTIVE 0→24。
  证据 `audit/2026-12-api-audit/stage614/f83_lifecycle_verification.json`。

### 追溯
- 镜像 `fundana:1.0.25`；schema 0065；契约 `fundana-risk-2026.12.1`；Stage 6.14。

## [1.0.24] - 2026-12-11

### Added
- **事件驱动总收益引擎（shadow）**：`fundana/metrics/totalreturn.py`，单笔收益按证据分级
  （已登记公司行为 → 累计口径显示分配 → 与净值比一致的供应商增长率 → 净值水平比），
  并提供 `daily_growth / event / accum / price` 四口径对照与独立参考比对。
  **未接入生产指标链路**：§4.3 五条件未全部满足，生产口径仍是 `daily_growth`。
- **前瞻留痕（§8）**：迁移 `0065_forward_revision.sql` + `forward_observation_revision` 台账，
  `record_revision()` 成为唯一写入口，记录首版、结论字段变化、同日修订链与输入版本。
- **发布评估台账（§5.1）**：`fundana/publish/assessment.py` + `publication_assessment` 落行，
  `assess-publications` CLI 与 `/api/v1/publications/current` 的 `meta.assessment` 暴露
  reconstructed 评估（重建时间、目标净值日、policy/context/universe 身份、分子分母、
  与发布记录值的差异）。没有冻结证据时 qualified 一律降为 incomplete，不冒充合格。

### Fixed
- 累计净值被供应商重置（如 007488 的 1.1505→0.1279）不再算出 −100% 总收益。
- 周更基金 `growth_pct` 全年为 0.0 时不再被当作"没涨"抹平整年收益（008012）。
- 分红事件按 `(前值, 当前]` 区间归属，周更/定开基金的分红不再因除息日不是观测日而丢失。
- **迁移评级误判**：`guards.classify_pending` 只看会执行的 SQL（剔除注释、按标识符边界匹配表名），
  0065 这类"注释提到 publication、新表有 publication_id 列"的纯加表迁移不再被判 high。
  要求本身未放松：动关键表仍是 high，无 WHERE 的 DELETE 仍是 critical。
- **覆盖数据集语义**：`/api/v1/meta/datasets` 把「数据集是否冻结」与「覆盖证据是否合格」拆成
  `status` / `evidence_status` 两个字段；证据缺失时显式 `status=unverified` 并给出原因，
  不再留空被读成"有日期"。

### Changed
- **UI（§9.3–§9.6）**：导航收成 4 个任务入口 + 「更多」分组抽屉（15 条路由不变）；
  窄屏榜单只渲染核心 7 列，首行从 811px 提到 389px（844 视口），九榜改下拉切换；
  概览把 run_id/generation 降为 details 并补发布净值日/指标日/覆盖/数据集/证据；
  基金详情 10 页签并成 6 组并保留旧深链；quality 页区分五个日期口径；
  零调用显示「无调用」；数据库页标明容器内口径；运行页区分「成功」与「僵尸回收」。

### 验证
- 宿主全量回归 1,667 tests / skipped 12 / OK。
- 榜单 DOM 对账四模式（桌面核心 / 桌面排序 / 全部字段 / 移动核心）mismatch 0，33 行逐列。
- 版本单一来源四处同步（`config/app.yaml`、`fundana/__init__.py`、`Dockerfile ARG`、README 徽章）。

### 追溯
- 镜像 `fundana:1.0.24`；tag `v1.0.24`；schema 0065；契约 `fundana-risk-2026.12.1`；Stage 6.14。

## [1.0.23] - 2026-12-11

### Fixed
- **榜单表头与单元格错位（F-91，P0）**：简洁视图里 472007 的「近1年年化」显示 0.15%（其实是 1 年最大回撤）、
  「最大回撤」显示 2.93（Sharpe）、「Sharpe」显示 10.00*（Sortino）、「Sortino」显示 19.43（Calmar）。
  根因是表头与单元格各写一份核心列标记：表头把 annual_1y 标成核心列，cell() 却把每个收益单元格
  固定标成 col-extra，折叠模式隐藏了单元格却保留表头，整行自「近1年年化」起左移一列。
- 列数文案写死「默认 12 个核心列」，与实际可见列数（12 或 13，取决于是否显示「名次」）不符。

### Changed
- web/app.js 的 RANK_COLUMN_SPECS 成为榜单列的**唯一来源**：表头、单元格、格式、排序键、可见性、
  列计数全部由同一份 spec 派生；col-extra 只由 spec.core 决定，结构上不可能再错位。
- 列开关按钮改为表达当前视图（「核心视图 / 全部字段」）并带 aria-pressed；表格说明写明
  「当前视图显示 X / 共 Y 列」、收益口径（区间收益 / 年化）、哪些列受口径切换影响。
- CSV 导出说明改为实际口径：导出**全部字段**（与页面列选择无关）、表头带单位、小数比率换算成百分点、
  缺失写空串、Sortino/Calmar 不截断（页面会按 CAPS 标 *）。

### 验证
- tests/test_stage614_ui_schema.py（8 例）：核心列集合 = spec 里 core: true 的集合、rankTable 不再手写单元格、
  列数文案不得写死、CSV 表头带单位且不重复。
- DOM 逐列对账（未部署代码 + 生产数据，4 种模式 × 33 行）：audit/ui/stage614/rank_dom_check.json，
  核心视图 12 列 / 全部字段 36 列 / 排序后补出「名次」列 13 列，0 处不一致。
- 全量回归 1,608 例（跳过 12）。

### 版本追溯
- tag v1.0.23 · 镜像 fundana:1.0.23 · schema 0064（无迁移）· 公式契约 fundana-risk-2026.12.1
- Stage 6.14 的 P0 部分；同阶段的收益引擎与证据链改动在其后版本交付。

## [1.0.22] - 2026-12-11

### Changed
- **版本号单一来源（F-87）**：`config/app.yaml:code_version`、`fundana.__version__`、Dockerfile `BUILD_VERSION`、README 徽章与 CHANGELOG 顶部版本由 `tests/test_release_version.py` 交叉校验；镜像标签、Git tag 与 `/api/v1/healthz` 返回的 `code_version` 不再各说一套。

### Fixed
- `/api/v1/healthz` 长期返回 `code_version: 0.1.0`，与镜像 `fundana:1.0.x` 脱节。

### 版本追溯
- tag `v1.0.22` · 镜像 `fundana:1.0.22` · schema 0064（无迁移）· 公式契约 `fundana-risk-2026.12.1`
- 本次只改版本声明与测试，不含业务逻辑变更；升级不需要维护窗口。

## [1.0.21] - 2026-12-11

### Added
- `GET /api/v1/meta/datasets`：数据集日期语义清单（F-84）。逐数据集给出 scope / as_of / available_at / 来源 / 版本 / 是否冻结 / 冻结值，冻结值与当前横截面不一致时标 `drift` 并写 warning。
- `fundana/datasets.py`：上述清单的只读实现，概览接口复用同一份数据，禁止用 `MAX(nav_date)` 或今日日期回填。
- `fundana guards guard-check`：一次输出变更风险、待迁移项、恢复点台账、自动迁移开关状态。
- 榜单行内的可申购状态：按 `fund_buyable_daily` 最新 `business_date` 批量补齐 `buyable_state` / `buyable_label` / `buyable_as_of`，缺失保持"未提供"，旧日期不冒充今天。

### Changed
- 概览的"指标日"改为以**已发布净值日**为参照（此前取旧 90% 覆盖路径的 effective_date，导致概览显示 12-04、榜单显示 12-10 的口径分裂）。
- `guards.points()` 改为按 `cursor.description` 组行，修复无 Row 工厂的连接下"台账里查不到恢复点"的误判。
- 前端信息架构：导航按"普通 / 研究 / 专业"三组排列（15 个入口全保留），概览顶部改为单行可信状态栏 + 可展开的十数据集明细，榜单默认 12 个核心列（其余 24 列可切换），基金详情空态统一为"该基金没有此项数据"，报告页改为安全 Markdown 渲染 + 标题导航 + 原文下载。

### Fixed
- 概览与榜单的净值/指标日期不一致（F-84）。
- 无 Row 工厂的连接下恢复点查询静默失败（守卫误判为"没有备份"）。
- 榜单"可申购"列 33 行全部显示"未提供"，而同一时刻基金详情页显示"可申购"——接口没 join 可申购表（F-86）。

### 版本追溯
- tag `v1.0.21` · 镜像 `fundana:1.0.21` · schema 0064 · 公式契约 `fundana-risk-2026.12.1`
- `fundana:1.0.20` 是未打 tag 的中间镜像（同一批 UI 改造的首次部署），已被 1.0.21 取代，不再单独记录。

## [1.0.19] - 2026-12-11

### Added
- **覆盖证据同日绑定（F-78 / 迁移 0064）**：`coverage_evidence` 把"同一天、同一快照、同一基金池"的分母/分子/模式/阻断原因冻结成不可变证据，绑定 `run_context_v2`、`screen_run`、`publication`（新增 5 列）。
- 覆盖状态五分类：`qualified` / `unqualified` / `incomplete` / `inconsistent` / `unbound`，API `GET /api/v1/coverage/status` 与 UI 同源展示。
- **迁移守卫（F-80）**：`fundana/guards.py` 恢复点台账（`recovery_point` 表）+ 变更风险分级；缺可用恢复点时拒绝迁移，`FUNDANA_AUTO_MIGRATE` 废弃。
- `fundana migrate`（评估 / `--apply` / `--backfill-ledger`）与 `fundana backup-retention`（日常 3 份 + 近 2 周各 1 份，PROTECTED 不删）。

### Changed
- `publish/commit`、`publish/gate`、`publish/emptycheck` 一律要求覆盖证据；`force` 只跳过"内容无变化"的幂等判断，不绕过覆盖硬门。
- 非空榜单不再盖过覆盖不合格：`emptycheck` 先判 `coverage_unqualified`。
- `run_context.build` 在证据与发布日不一致或不合格时清空有效净值日（四件套同时清），历史快照保留但只能作为历史状态。

### Fixed
- 备份 manifest 未落盘 `protected`/`includes_raw`（F-77），导致守卫认领失败、`migrate --apply` 被自己拦住。
- `scan_backups` 不识别 `--out` 产生的嵌套包（F-81）。
- UI：概览数据状态改读 `/api/v1/coverage/status`；研究页写死"增强债正式榜 0 只"；跟踪榜写死"只积累 1 个交易日"；`#/fund/999999` 裸错误码；移动端 390 宽横向溢出；榜单 31 列无冻结列。

### Upgrade
- 需要迁移 0064（high）。升级前必须有 24h 内含 raw 的恢复点；`migrate --apply --backup-root <包>` 会自动把磁盘包认领进台账。
- 旧上下文（0064 之前）没有冻结证据，覆盖状态如实返回 `unbound/unverified`，下一次真实发布才写入证据。

## [1.0.18] - 2026-12-11

### Added
- `fund_lifecycle_state`（0063）：生命周期三态分离（lifecycle/disclosure/availability），未知不再等同 NOT_DUE。
- 前瞻评估支持 `due_only` 刷新（F-69），已成熟 cohort 不再每次全量重算。

### Changed
- `split_factor` 语义统一为**份额倍数**（0062），旧行按新语义反转。
- 赎回费六档（30/90/180/365/1095/1825）统一计算，删除"持有 ≥365 天费率为 0"的硬编码。

### Fixed
- 参考计算与契约的对称截断不一致（CAPS）。
- 持仓解析按 `td` 序号取列导致的列错位（`parsers._zqcc_rows`）。

## [1.0.15] - 2026-12-10

### Added
- 覆盖率三档策略（`legacy` / `active_pilot` / `formal`）：到期 ≥97%、全量 ≥88%，旧 90% 线仅在 `formal` 档叠加。
- `fund_metric_daily.end_date`（0059）与 `data_flags.metric_end_date`。
- 家族（`fund_family`）修复：成员、主份额、空家族一次性归零重建。

### Fixed
- 前瞻评估只刷新新建 cohort，导致 `forward_observation` 长期停在 `not_ready`。
- 决策置信度饱和在 80.954（数据质量项目标数 10、实际 8 键）。

## [1.0.11] - 2026-12-10

### Added
- `fund_holding_bond` 权重与隐含净值偏离校验、`fund_scale_history` 口径修正。
- 榜单目录 API `/api/v1/meta/boards` 与策略证据 API `/api/v1/strategy/evidence`。

### Changed
- 覆盖率门禁接入 `run_context` 与 `daily.publish_gate`，`active_pilot` 档下允许"全量不足但到期达标"的发布。

## [1.0.10] - 2026-12-10

### Added
- 公司行为事件表（0061）：分红/拆分事件带来源与哈希。
- 披露日历（F-60）：周更/不规则/未知披露节奏分类，到期覆盖率与全量覆盖率分开计算。

### Fixed
- 分红口径：累计净值 ≠ 总收益，改为"单位净值 + 公司行为"还原。
- 拆分被误记为收益（`split_ratio` 记 0 并标注）。

## [1.0.7] - 2026-12-10

### Changed
- 指标契约升级到 `fundana-risk-2026.12.1`：收益窗口禁止零补齐、跨缺口按净值水平还原整段、`dropped_obs` 与 `return_basis` 落库。
- Sortino 分子改为 `(年化收益 − MAR)`，MAR 按频率折算；超界值按契约对称截断并标 `cap_hit`。
- 零回撤不再产生无穷 Calmar，改为 `not_applicable_zero_drawdown`。

### Fixed
- 阈值三层混用（母体分位 / 冻结 floor / 动态开关）不可复现。
- 榜单冗余（`stable` ⊃ `core` ⊃ `core10`）与六榜共用同一分数。

## [1.0.3] - 2026-12-10

### Added
- 发布恢复（`publication_recovery`）：失败轮次向前重发，历史指纹校验。
- 运行上下文 v2 与基金池快照（`universe_scope_v2`）、验证批次（`validation_batch`）不可变。

### Fixed
- 有效净值日回退到旧日期（F-37）。
- 净值日期证据缺失（`flat_unproven` / `unproven_no_reference`）仍进正式指标（F-39）。

## [1.0.0] – [1.0.2] - 2026-12-08 ~ 2026-12-10

首个可运维版本：多源采集、九周期指标、L1–L10 筛选、不可变发布与校验、Docker Compose 双容器（api + scheduler）、状态包备份与恢复。
细节见 `audit/reports/archive/` 与 `docs/OPERATIONS.md`。

---

## 追溯约定

| 概念 | 例子 | 说明 |
|---|---|---|
| 软件版本 | `v1.0.19` / `fundana:1.0.19` | Git annotated tag 与镜像标签必须一致，且指向同一 `GIT_SHA` |
| schema 迁移号 | `0064_coverage_evidence_and_guard.sql` | 与软件版本独立递增，只增不改 |
| publication generation | `gen 100` | 每次成功发布 +1，与版本无关 |
| 开发审计阶段 | `Stage 6.13` | 内部审计批次，不是发布物 |

对应关系以 `audit/reports/current/audit_report.md` §0.0 的"当前生产"表为准。
