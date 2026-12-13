# 缺陷关闭矩阵（findings_closure_matrix）

对象：第四阶段 `reports/archive/round4/remaining_findings.md` 的 F-01…F-23，加上 Stage 5.1 新增的 F-24…F-29、Stage 6.2 新增的 F-30…F-36、Stage 6.3 新增的 F-37/F-38/F-39、Stage 6.4 新增的 F-40…F-44、Stage 6.5 新增的 F-45（共 **45 项**；最新统计与三态见文末「Stage 6.4 更新」与「Stage 6.5 更新」，后者覆盖 F-37/F-39/F-42/F-44/F-45/F-10 与融合层三态）。
判定标准（用户口径）：**FIXED 必须有实际修复代码 + 通过的验证证据**，只有方案或日志不算。
生成时间：2026-12-08 17:05；Stage 5.1 修订 2026-12-08 23:00；部署后修订 2026-12-08 23:55；**Stage 6.6 修订 2026-12-10 13:10（生产已部署 1.0.3，最新统计见文末「Stage 6.6 更新」：FIXED 39 / PARTIAL 3 / OPEN 1 / BY-DESIGN 1 / DEFERRED 1）**（Asia/Shanghai）。
状态统计（历史快照，**39 项** = F-01…F-39；**最新统计以文末「Stage 6.5 更新」为准 = 45 项：FIXED 37 / PARTIAL 2 / OPEN 2 / 观察 1 / BY-DESIGN 1 / BY-ROOT-CAUSE 1 / DEFERRED 1**；Stage 6.4 的 44 项口径 FIXED 37 / OPEN 4 已被 Stage 6.5 取代）：**FIXED 36 / OPEN 1（F-29 备份哈希性能项）/ BY-DESIGN 1（F-34，业务语义，非缺陷）/ DEFERRED 1（F-21 Docker Desktop 无人值守）/ PARTIAL 0**。F-38 的成规模误判经定位是 F-39（采集层幻影行）的**症状**，F-39 修复后同一回放不再出现，故 F-38 按「根因修复」关闭，残留口径风险另注。

> **Stage 6.3 逐项核对（2026-12-09 17:15）**：用户 §六.1 建议的「FIXED 32 / PARTIAL 1（F-30）/ OPEN 1（F-29）」基于上一轮报告状态；本轮 F-30 **第一层**已实际实现（`daily.previous_effective_date` 取 `runcontext.latest_published` 的 nav_as_of）并在真实 gen96 副本上两次实测 `controlled_skip / no_new_effective_date`，故 F-30 由 PARTIAL 转 FIXED（生产未生效另记三态）。同时新增 F-37（已修）与 F-38。**17:50 追加**：F-38 的根因定位为 F-39（B1 快照收盘后 showday 标签超前一天，采集层写出幻影行），已在 `collect.py` 修复并用 rc27 回放验证（库内无 12-09 行、date_issue 22.15%→0.38%、发布 gen95 成功），F-38 随之关闭；新增 F-39 计入总数，故最终为 39 项、OPEN 1（F-29）。**FIXED ≠ 生产生效**，三态见文末 Stage 6.3 表。

> **Stage 6.2 更新（2026-12-09 14:00，rc19）**：F-30 由 OPEN 转 **FIXED（代码+隔离验证）**——第一层改为「采集后按正式数据/配置/指标/筛选输入指纹判定」，第二层签名去掉 `universe.context_id`（身份不是内容）；真实 0050 生产副本 daily4 实测 `publish_skip / no_material_change / previous_generation 99`，无新增 publication。F-34 判定为**业务语义而非缺陷**：`prev_publication_id` 指「上一不同业务日（净值日）的快照」，gen96→gen94 合法（详见 F-34 段）。F-35 追加 `generation_state_mismatch` 硬拦截（DB 与 state 不一致默认报错，需显式 `FUNDANA_ALLOW_GENERATION_GAP` 才放行），不再用「取最大值」掩盖状态错配。F-31/F-32/F-33/F-35 仍是**代码已修、生产未生效**。

> 修订说明（三处口径纠正，用户 m06012 §四 要求）：
> 1. 17:05 版摘要写"FIXED 20 / PENDING 2"，但总表逐行数出来是 FIXED 22 + DEFERRED 1 —— 以总表逐行计数为准。Stage 5.1 新增 F-24…F-27 四项并全部修复，故本轮为 **FIXED 26 / DEFERRED 1**。
> 2. **FIXED ≠ 生产风险已消失**。本文件新增"三态记录"：代码实现 / 隔离验证 / 生产生效，任何一列为 ✗ 都不得在对外材料里说"已解决"。
> 3. 测试数：第四阶段基线 907 → rc11 时点宿主 **1,044 收集 / 11 跳过 / 1,033 通过**、镜像内 1,044/12/1,032；**部署后最终态（rc13）镜像内 1,049 收集 / 12 跳过 / 1,037 通过（300.4s）**，宿主计数相同（1,049 收集 / 11 跳过 / 1,038 通过）。净增 **142**（1,049−907）。“142 项专项”是 9 个新模块自身用例合计，与全量净增恰好同值但**不是同一概念**（新增模块用例 142 + 旧模块新增 3 − 早期被合并/替换的 3）。

## 总表

| ID | 级别 | 缺陷一句话 | 状态 | 关键证据 |
| --- | --- | --- | --- | --- |
| F-01 | P1 | 门禁按 `nav_as_of` 取校验，当日 17,062 行未进门禁 | FIXED | 批次化 + `validation_batch/validation_context`；事故行回放双 block；G6 实测 pass（批次 daily-c0221cc5709bb813 / 17,061 行） |
| F-02 | P1 | soft 排在日期判定前，3,133 条错位被吞 | FIXED | 分支重排 + `date_class` + 证据分级（F-25） |
| F-03 | P1 | `run_context` 主键=业务日，可被覆盖 | FIXED | `run_context_v2`/`universe_scope_v2` append-only；test_run_snapshot 9 项；G6 实测 context e0543a83… |
| F-04 | P1 | 有效净值日双口径 + `or nav_date` 伪造 | FIXED | 三池 `coverage_report`；`as_of=ctx["nav_as_of"]`，为空即失败；G6 实测 90.99% |
| F-05 | P1 | 236 只新基金永久排除、覆盖率虚高 | FIXED | `no_nav_never` 进分母；`unknown_lifecycle` 单列+冲突码；G6 实测 no_nav_never 40 / unknown 99 |
| F-06 | P1 | 缺口发现三盲区、gave_up 当已解决 | FIXED | `discover_gaps` 三类扫描 + 优先级/退避；G6 实测入队 2,098（historical 1,486 / missing 473 / never 139） |
| F-07 | P1 | 阈值"有一个非空即可用"，k=5 吞缺项 | FIXED | 7 项必要阈值 + `threshold_availability`；G6 实测冻结 42 条阈值 |
| F-08 | P1 | 无 PIT，历史筛选可用未来指标 | FIXED（能力有限） | `metrics/pit.py` 四级证据 + 门禁 `pit_provenance`；见下方残留（季度快照有数据，逐日 PIT 没有） |
| F-09 | P1 | 备份与生产同卷、无自动备份 | FIXED | `backup.py` + 卷外 `./backups` + 周期触发（与 daily 解耦）+ 启动宽限；G1 生产备份 23m7.5s 通过 |
| F-10 | P1 | 5,729 行 raw 缺失、5,272 行仍标 ok | FIXED | `raw_evidence_gap` + 巡检 + 合法重取（新 sha/新时间）+ `origin/replaces_sha`；G6 实测 original 91,440 / refetch 13 |
| F-11 | P1 | daily 无跨进程互斥 | FIXED | `lock.py` DB 锁 + fence + 心跳（主连接 beat）+ 过期接管；G6 实测 fence=1、心跳推进到 22:23:50 |
| F-12 | P2 | guard 仅全空才查，正式榜 0 被观察榜掩盖 | FIXED | `formal_only` 判据 + 单榜三态（合法空/未评估/计算失败）；G6 实测 enhanced_empty 为合法空榜 warning |
| F-13 | P2 | verify 只看 validated.json | FIXED | `verify_db` 五方比对 13 类问题码；`verify --db`；G6 实测 ok=true |
| F-14 | P2 | 无官方回滚，改指针/改号即可"回滚" | FIXED | `forward_republish` + 历史指纹 + `publication_recovery` |
| F-15 | P2 | freeze_skipped 不落库、batch 不含配置指纹 | FIXED | 0047 `freeze_status` + `resolve_batch_id` + `load_frozen(config_hash)` |
| F-16 | P2 | 健康页与门禁双口径、不告警 | FIXED | `_nav_block` 重写 + 三池字段 + `ctx_vs_recomputed` 冲突；G6 health/daily 200 |
| F-17 | P2 | 镜像卫生（`.env`/`.git`/audit 残留、无 label） | FIXED | hygiene 三模式 + Dockerfile LABEL + 构建期门禁；最终镜像 rc11 121 py 全等 |
| F-18 | P2 | 文档自相矛盾（P1 数量、87.77% 语义、92.78%） | FIXED | 三处就地校正 + 附录 B + 本文件三处口径纠正 |
| F-19 | P2 | 跨源统计失真（批次、pair_kind、双计、missing） | FIXED | `_check_id` 带批次 + vendor 判定 + DELETE 本批 + legacy 单列；G6 实测跨源 1,415 行 / 93 交易日 / 不一致 0.07% |
| F-20 | P2 | require_cross_source=false 长期无独立样本 | FIXED | `coverage_alarm` + 健康页 `cross_source` 块（配置未改） |
| F-21 | P3 | Docker Desktop 随登录启动 | DEFERRED | 需 Windows 服务/WSL2 systemd，属基础设施决策；不阻塞上线，但"无人值守"不得宣称已验证 |
| F-22 | P3 | 同日重跑沿用旧阈值线 | FIXED | 同 F-15 |
| F-23 | P3 | 4 批历史毒化行 | FIXED | 三重防御：全局全 NULL / 风格全 NULL / 指纹不符 均不加载 |
| **F-24** | P1 | `collect_status` upsert 漏 `nav_date_md`/`observed_at`，同日二次采集把日期写旧 | FIXED | 原始响应逐行比对 27,314 条日期不符、值 0 不符；修复后 G6 实测 stale_snapshot_date 0 |
| **F-25** | P1 | 数值精确匹配被当作日期错位硬证据（债基连续多日同值） | FIXED | confirmed 需第三方/可靠日期字段，value_only → suspected；实测 10.15% 相邻日对完全同值、最长连续 13 日 |
| **F-26** | P2 | `publication.context_id` 未落库，发布↔上下文在库中断链 | FIXED | commit 写 context_id + 回归用例；隔离 daily 实测 gen95 曾为 NULL → 已定位并修 |
| **F-27** | P1 | 后台心跳用第二条连接，WAL 快照失效导致 cross_check/metrics `database is locked` | FIXED | 对照实验：带心跳 25.0s 失败 / 不带心跳 25.3s 成功；改为主连接 `beat()` 后 G6 daily 250.3s 全阶段 ok |
| **F-28** | P1（部署后暴露） | 调度器单线程跑 daily/备份期间完全不写心跳，`/api/v1/health/daily` 判 `scheduler` fail（生产实测 503，age 7,983s） | FIXED | `deploy/docker/scheduler.py` 新增 `run_with_beat(job, beat_fn, interval=POLL_SECONDS)` 守护线程每 30s 保活 + `beat(light=True)`；BeatDuringJobTest 3 项；rc12 上线后 health/daily 由 503 → 200 |
| **F-29** | P3（性能） | `backup.create()` 副本落盘后立刻对整份 7.6GB 算 sha256，宿主 bind mount 上多花约 12 分钟（真规模备份 22m4s 中约一半是重复读） | OPEN | 功能正确（`verify()` 依赖该 sha），优化手段=边拷边算/增量哈希；不阻断上线，本轮按不扩范围未改 |
| **F-36** | P1（上线阻断） | `db.migrate()` 用 `conn.executescript`：隐式 COMMIT + 逐句自动提交，多语句迁移中途失败留半套 schema 且不记账，重跑撞 `duplicate column name` | FIXED | `split_statements()` + 单事务逐条执行 + 失败整份回滚 + 记录同事务；真实 8GB 生产副本复位后 0051 应用 1.081s、幂等、失败注入回滚干净；`tests/test_migration_atomic.py` 6 项 |
| **F-37** | P1（上线阻断） | 有效净值日判定分母含「从无净值的新基金」：12-09 业务日应披露池 8,742（含当日新入库 483 只），覆盖 7,771/8,742=88.96% < 90% → 有效日回退 2026-12-04 → 跨源校验拿 12-09 快照比 12-04 净值 → 大面积 suspected → 阻断发布 | FIXED（隔离验证） | `universe.py:259-278` 日期判定改用 `eligible`（有 `first_nav_date` 的成员）作分母，对外覆盖率口径不变；隔离副本 rc25/rc26 上同一库 `nav_as_of` 由 12-04 变 12-09；`tests/test_batch_c.py::test_effective_date_ignores_funds_without_any_nav` + `test_ops_health.py` 同步 |
| **F-39** | P1（数据正确性） | B1 全市场快照在收盘后把 `showday[0]` 改成「今天」而净值仍是上一交易日 → `collect_nav_snapshot` 直接按 `showday[0]` 写库，给今天写一行「昨天的净值」，并把「前天的净值」写到昨天（双错一天）；最新有效净值日被污染，且让跨源校验把正常数据判成日期错位（F-38 的 1,909 条即其检出） | FIXED（批次判定）→ **PARTIAL（Stage 6.5）** | 证据：raw `3b558e01…`（fetched 2026-12-09T16:30:25+08:00，4.7MB）解压后 `showday "2026-12-09","2026-12-08"`、000003 cur 0.916 / prev 0.908；TX-03 同时刻 000003 12-07=0.9080、12-08=0.9160、无 12-09。修复 `collect.py::_snapshot_label_shift`（样本≥50、相等比例≥60% 判超前 → 按 showday[1] 写、不回补 prev）。验证：`tests/test_collect_snapshot_labels.py` 4 项；rc27 回放库内 12-09 行数 0、date_issue 0.38%、发布 gen95 `1435eda8…` |
| **F-38** | P1（上线阻断） | `validate/cross.check_daily` 用 `src_snapshot_status(business_date)` 比 `fund_nav_daily(nav_as_of)`：上游快照当天只更新一部分时，未更新基金的值仍等于上一交易日净值 → 被 `alt_hits` 命中 → 归 `date_shift_suspected`。三次真实运行 1,909–1,923 只（22%）> `date_shift_ratio_max` 5% → `publication_blocked: validation_date_alignment` | **BY-ROOT-CAUSE（并入 F-39，不计 FIXED）** | 与 F-02 的区别：F-02 是库里无当日净值，F-38 是库里有当日净值而快照滞后；改分类会直接降低 date_issue，属禁止的「靠改分类降异常率」，需先设计证据门槛（nav(as_of) 存在 + 快照自报日期==上一交易日 + 独立渠道佐证）再评审 |

## 三态记录（代码实现 / 隔离验证 / 生产生效）

用户要求：**FIXED ≠ 生产风险已消失**。下表是三列记录；任何一列为 ✗ 都不得在对外材料里说"已解决"。

> 本节表是 **2026-12-08 22:40（部署前）快照**，保留作历史。部署后的真实三态见文末「三态记录（部署后，2026-12-08 23:50）」。

| ID | 代码实现 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- |
| F-01 门禁读对证据 | ✓ gate/cross/runcontext | ✓ 事故行回放 block + G6 实测 pass | ✗ 未部署 |
| F-02 soft 吞日期 | ✓ 分支重排 + 证据分级 | ✓ 3,133 条复现；修复后 0.98% | ✗ 未部署 |
| F-03 快照不可变 | ✓ run_context_v2 | ✓ test_run_snapshot 9 项 + G6 context e0543a83 | ✗ 表尚未建 |
| F-04 有效净值日单口径 | ✓ universe.coverage_report | ✓ HealthPoolTest + G6 90.99% | ✗ 未部署 |
| F-05 新基金永久排除 | ✓ no_nav_never 进分母 | ✓ ThreePoolTest / G6 no_nav_never 40 | ✗ 真实 236 只待部署后审计 |
| F-06 缺口发现盲区 | ✓ discover_gaps 三类 | ✓ DiscoverGapsTest + G6 入队 2,098 | ✗ 未部署 |
| F-07 阈值可用性 | ✓ 7 项必要阈值 | ✓ TestThresholdAvailability + G6 冻结 42 条 | ✗ 未部署 |
| F-08 PIT | ✓ metrics/pit.py + 门禁 | ✓ test_batch_d + G6 pit_provenance pass | ✗ 历史日仍会 block（见残留） |
| F-09 备份 | ✓ backup.py + 周期触发 | ✓ G1 生产备份 23m7.5s + 恢复 817.6s | ✗ 生产首轮自动备份待跑 |
| F-10 raw 证据身份 | ✓ origin/replaces_sha | ✓ RawEvidenceTest + G6 original 91,440 / refetch 13 | ✗ 生产巡检待部署后 |
| F-11 互斥 | ✓ lock.py + fence + beat | ✓ test_daily_lock 6 + LockTest 13 + G6 实测 | ✗ 锁表尚未建 |
| F-12 空榜 | ✓ formal_only + 作用域三态 | ✓ 21 项 guard 测试 + G6 enhanced_empty | ✗ 未部署 |
| F-13 verify 联合校验 | ✓ verify_db 13 类问题码 | ✓ VerifyDbTest 4 项 + G6 ok=true | ✗ 未部署 |
| F-14 官方回滚 | ✓ forward_republish | ✓ RecoveryTest 7 项 | ✗ 未部署 |
| F-15/F-22 阈值批次绑定 | ✓ 0047 + resolve_batch_id | ✓ TestBatchConfigBinding | ✗ 未部署 |
| F-16 健康双口径 | ✓ _nav_block 重写 | ✓ test_ops_health 47 项 + G6 health 200 | ✗ 未部署 |
| F-17 镜像卫生 | ✓ hygiene + LABEL | ✓ 构建期拦截 + rc11 121 py 全等 | ✗ 生产容器仍是 1.0.1 |
| F-18 文档矛盾 | ✓ 三处校正 + 附录 B | ✓ 本文件与 §8 校正 | — 文档项 |
| F-19 跨源统计 | ✓ 批次/vendor/去重 | ✓ test_validation_batch 10 项 + G6 跨源 1,415 行 | ✗ 未部署 |
| F-20 跨源告警 | ✓ coverage_alarm | ✓ test_batch_d | ✗ 未部署 |
| F-21 无人值守 | ✗ 未改 | ✗ | ✗ DEFERRED |
| F-23 历史毒化行 | ✓ 三重防御 | ✓ TestBatchConfigBinding | ✗ 库内仍留 4 批（有意保留） |
| F-24 采集日期写旧 | ✓ collect_status upsert | ✓ 原始响应逐行比对 + 修复后 0 陈旧 | ✗ 未部署 |
| F-25 日期证据分级 | ✓ cross.check_daily | ✓ 同值率实测 10.15% + G6 疑似 29/确认 0 | ✗ 未部署 |
| F-26 publication.context_id | ✓ commit.py | ✓ test_commit_records_context_id + rc11 | ✗ 未部署 |
| F-27 心跳连接 | ✓ lock.Lease.beat | ✓ 对照实验 + G6 250.3s 全阶段 ok | ✗ 未部署 |

### 测试数口径

- 第四阶段基线：**907** 项通过（skipped 11）。
- Stage 5.1 宿主工作树：**1,044** 收集 / 11 跳过 / 1,033 通过（193.587s），**净增 137**；最终候选镜像 rc11 内 1,044 收集 / 12 跳过 / 1,032 通过。
- 最终候选镜像内（rc11）：**1,044 收集 / 12 跳过 / 1,032 执行全 OK**（282.1s）。
- 部署后最终态（rc13）：镜像内 **1,049 收集 / 12 跳过 / 1,037 通过**（300.355s）；净增 1,049−907 = **142**。
- 口径提醒：镜像内比宿主多跳 1 项（zstd 命令行用例），所以"通过数"相差 1 属正常，不要当成失败。
- 专项测试"142 项"指 9 个新模块自身的用例合计，与全量回归的净增数不是同一概念，不要相加。

## 逐项证据与残留

**F-01**｜`gate.evaluate` 新增 `validation_context`、`validation_batch`；`cross.batch_for_run` 精确定位本轮批次；`summarize(batch_id=…)` 唯一入口。证据：隔离回放（生产 12-08 快照）批次 `daily-d4d0b1bf0d34f51f` rows=17,062 → 门禁可读；事故运行无批次 → block；G6 实测 `daily-c0221cc5709bb813` 17,061 行 pass。残留：历史运行永久无批次，永远走 block（设计如此，不回填）。

**F-02**｜分支顺序 `pass → alt_hits → soft → latest_v`；`date_class` 九值。证据：3,136 条 soft 中 3,133 条精确等于 12-07 净值（Stage 5.1 重放复现），`comparable` 8,218→5,085，`date_issue` **37.61%**（3,273/8,703）。**Stage 5.1 校正**：该 3,133 条的根因是我们自己的 upsert 写旧了 `nav_date_md`（F-24），不是供应商错位；修复后同一批数据 `date_issue` 0.98%（85/8,703）。数值命中另一日现记 `date_shift_suspected`（`evidence=value_only`），confirmed 需第三方来源或可靠日期字段（F-25）。残留：当前库无独立第三方净值源，confirmed 恒为 0。

**F-03**｜`context_id=sha1("ctx|run_id|bd")[:32]`；`link_context` 独占绑定；`mark_status` 终态不可改写。证据：`tests/test_run_snapshot.py` 9 项 + G6 实测 context `e0543a83e1d3740072564ad9df3c78d7`（universe 8,228 / covered 7,487 / 90.99%）。残留：旧 `run_context`/`universe_scope` 表保留只读核对。

**F-04**｜`universe.coverage_report` 的 `primary_pool="should_disclose"`；`current`（当天实际覆盖）与 `effective_date` 分开；`conflicts` 两种码。证据：`HealthPoolTest`；G6 实测 90.99%（应披露 8,228 / 覆盖 7,487）、筛选池 7,487（当日 100%）、监控池 9,215（84.23%）。残留：90% 门槛仍是配置值，未调。

**F-05**｜`no_nav_never` 进 `should_disclose`；`unknown_lifecycle` 进分母并报冲突。证据：`ThreePoolTest`；G6 实测 by_reason included 8,088 / discovered_today 514 / lifecycle_liquidated 445 / no_nav_never 40 / stale_no_nav 28 / unknown_lifecycle 99 / grace_new_fund 1。残留：真实生产 236 只身份审计在部署后跑。

**F-06**｜三扫描 + 优先级（base_pass=1 / 当日 5 / 历史 20 / never 50）+ 退避 + `gave_up_at`。证据：`DiscoverGapsTest` 5 项；G6 实测入队 2,098、gave_up 0。残留：`lookback_days` 默认 5 天，跨窗口历史缺口不自动发现。

**F-07**｜7 项必要阈值全在才 `usable`。证据：`TestThresholdAvailability` 四态；G6 实测 `daily-2026-12-08-v11` 冻结 42 条、freeze_status=frozen。残留：`DYNAMIC_MIN_STYLE_N=15` 与 `k=5` 沿用原策略。

**F-08**｜`pit.py` 四级证据 + `pit_provenance`。证据：`test_batch_d.py`；G6 门禁 pass（"指标来自 daily 快照 as_of=2026-12-08，7,861 只/20,163 行"）。**残留（口径纠正）**：`fund_metric_snapshot` **不是空表**——实测 248,763 行、8 个季度快照（2024-12-31…2026-09-30），`fund_metric_daily` 自 2026-12-01 起才有逐日行。所以能力边界是"季度快照 + end_date 截断 + 逐日表仅近 6 个交易日"，**不是完整历史 PIT**；历史日若只落到 `recomputed` 仍会 block，这是有意的。

**F-09**｜`backup.py` 全链路 + 调度自动 + 健康三判据 + **reports↔DB 交叉核对**。证据（三组数字，不要混用）：
- **错配体**（库 gen 93 / reports gen 94）：22m2s / 7,440,270,929B → 恢复后 `verify --db` 报 `run_mismatch`，证明交叉核对必要；
- **一致体**（drill 库 gen 93 + gen93 reports）：21m40s / 7,529,287,843B → 恢复 770.6s、`verify --db ok`；
- **G1 生产状态包**（本次上线用）：`20261208T205752-pre-1.0.2` / **23m7.5s（1387.5s）** / 7,621,335,629B / quick_check ok / reports 与 DB 同为 gen 94 / `out_inside_production_volume=false` / 已打 `PROTECTED` 标记。
残留：保留策略只做了逻辑测试；备份与生产同盘（出卷但非异机），外置目标待定；`restore` 不自动解包 `raw.tar.gz`。

**F-10**｜巡检 + 状态机（missing/external_file/recovered/unrecoverable）+ 重取新身份。证据：`RawEvidenceTest`；G6 实测 `origin=original` 91,440 / `refetch` 13，巡检 500 只扫描、20 次重取（12 成功 / 8 失败）。残留：**原始对象永久无法恢复**，只能保留 `missing` 标记；`refetch` 是"重新取得的替代响应"，不是恢复原对象。

**F-11**｜`daily_lock` + `Lease` + `fence` + `LockLost`。证据：`test_daily_lock.py` 6 项 + `LockTest` 13 项；G6 实测 owner `f68183952372:12:32fed167`、fence=1、心跳 22:20:10→22:23:50、22:25:06 释放。残留：ttl 默认 1800s；SIGKILL 后最迟 30 分钟可被接管。

**F-12**｜`formal_total==0` 即分类；单榜空三态（合法空 / 未评估 / 计算失败）。证据：`TestFormalBoardBlindSpot` 7 项 + `test_publish_guard` 21 项；G6 实测 `enhanced_empty`（"增强榜为空（逐只差项见 diagnostics/enhanced_near_miss.csv）"）+ `board_ratio not_applicable`，未被判成计算失败。残留：合法空榜白名单未新增业务白名单。

**F-13**｜`verify_db`。证据：`VerifyDbTest` 4 项 + G6 `verify --db ok=true`（files 252 / db gen 94 / problems []）。残留：DB 侧只校验最新 generation 与榜单计数，不逐个 revision 重算 sha。

**F-14**｜`forward_republish`。证据：`RecoveryTest` 7 项。残留：向前重发按当前库重建产物，不等同恢复归档 revision。

**F-15/F-22**｜0047 + `resolve_batch_id` + `load_frozen(config_hash)`。证据：`TestBatchConfigBinding`。残留：历史批次名不带配置指纹。

**F-16**｜`_nav_block` 重写。证据：`test_ops_health.py` 47 项；G6 `/api/v1/health/daily` 200。残留：`ctx_vs_recomputed` 容差 0.5pp 是经验值。

**F-17**｜`hygiene.py` + `.dockerignore` + Dockerfile。证据：构建期真实拦截 `backups/drill/…/fundana.db`；最终镜像 rc11 121 py 全等、LABEL 齐（version=1.0.2-rc11 / revision=stage51-rc11）。残留：生产容器 `/app/.env` 需在部署新镜像后确认消失。

**F-18**｜三处文档校正 + 附录 B + 本文件三处口径纠正（FIXED 计数、测试净增、备份耗时）。

**F-19**｜`_check_id` 含批次、vendor 判 pair_kind、DELETE 本批、missing 独立统计、legacy 不进分母。证据：`test_validation_batch.py` 10 项；G6 实测 `daily-c0221cc5709bb813` 17,061 行（pass 16,546 / mismatch 0 / date_class 17,061）、跨源抽样 `cross_sample-5c51b5a45c15f9ca` 1,415 行（dj_nav，mismatch 1）。残留：`check_sample` 仍是 250 天抽样。

**F-20**｜`coverage_alarm` + 健康块。证据：`test_batch_d.py`；G6 门禁 cross_source pass（1,415 行 / 93 交易日 / 不一致 0.07%）。残留：`require_cross_source` 仍 false。

**F-21**｜DEFERRED。事实：Docker Desktop 29.9.3，引擎随用户登录启动。不阻塞本次上线，但"无人值守自动日更"不能宣称已验证。

**F-23**｜三重防御（见 §F-15）。残留：4 批历史毒化行仍在库（全 NULL、n=9），保留作审计证据。

**F-24**｜`collect_status` 的 `ON CONFLICT(business_date,code) DO UPDATE` 只更新值不更新 `nav_date_md`/`observed_at`，同日 07:30 与 13:25 两轮采集后值被刷成 12-07、日期仍停 12-04。证据：12-08 的 30,099 行只引用 2 个 raw（30,000 行 `775ed21dbe16` = 13:25:02 全市场快照 4,460,218B；99 行 `cca0e48edd60` = 07:30 旧 body）；逐行比对 date_mismatch 27,314 / value_mismatch 0 / match 2,785。修复：upsert 同时更新 `nav_date_md/name/type_text/min_purchase/fee_pct/flag_code/observed_at/raw_sha256`。验证：G6 实测 `stale_snapshot_date=0`。残留：历史轮次被写旧的日期无法回填（原始响应仍在 raw，可追溯）。

**F-25**｜证据分级。`cross._raw_snapshot_dates` 优先用原始响应日期；`_third_party_confirms` 要求同日同值且来源非东财系；否则 `date_shift_suspected`。实测支撑：近 10 个交易日 8,282 只基金、91,529 个相邻日对中 **9,286 对（10.15%）数值完全相同**，4,090 只有过同值对，最长连续 13 个交易日同值——数值相等不能证明日期。另实测 `ambiguous_equal_dates=4,692`（同日 pass 但数值也命中另一日），仅计数不改判。

**F-26**｜`commit()` 的 INSERT 不含 `context_id`，导致 gen95 的 `publication.context_id` 为 NULL（只能靠 run_id 反查 `run_context_v2`）。修复：INSERT/ON CONFLICT 都写 `context_id=run["context_id"]`；新增 `test_commit_records_context_id`。

**F-27**｜`Lease` 原用第二条 sqlite 连接做后台心跳，每 30s 一次 commit 推进 WAL，使主连接的读快照失效，主连接下一次写立即 `SQLITE_BUSY`（`database is locked`），恰好打在 cross_check→metrics 窗口。证据：对照脚本 `stage51/snapshot_conflict.py`——带心跳 25.0s 失败（12 次 beat）、不带心跳 25.3s 成功写入 17,061 行。修复：删除后台线程，改主连接 `beat()`，在 6 个阶段边界调用。验证：G6 daily 250.3s 全阶段 ok。

## 仍需用户确认（不属缺陷，属决策）
1. 生产迁移窗口（0046–0050 迁移本身 2.06s，但含备份/验证/启动/首轮 daily，整体按 40 分钟估）。
2. ~~是否重发 generation 94~~ → 已定：**不重发**。Gen 94（`20261208T132728-screen-4553f3`）是真实成功发布（base 3075/formal 160/发布 48），从未在新门禁下运行只是"新证据缺失"，不补造 context_id/validation_batch。
3. 备份落盘位置与是否复制到外部磁盘（当前 `fund/backups/`，外置目标待定）。
4. 镜像回退是否保留 1.0.0（已知 raw 兼容问题，建议只保留 1.0.1 与 1.0.2）。

## 三态记录（部署后，2026-12-08 23:50 实测）

前提事实：23:00:48 生产迁移到 schema `0050_publication_recovery.sql`（表 67→75）；23:01 首轮 `trigger=auto` daily 成功发布 gen95；23:39 切 rc12（D-1）；23:49 切 rc13（两条告警）。api 与 scheduler 同镜像 `sha256:83446bf2…`、RestartCount 0、healthy。

| ID | 代码实现 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- |
| F-01 门禁读对证据 | ✓ | ✓ | ✓ 首轮 daily 读 `validation_batch daily-b495ca2f5143d3dd`（17,061 行）与 `run_context_v2` 上下文，非旧证据 |
| F-02 soft 吞日期 | ✓ | ✓ | ✓ 首轮 same_day 8,273 / suspected 29 / 确认 0 / 异常率 0.98% |
| F-03 快照不可变 | ✓ | ✓ | ✓ 表已建，1 行 context（8,228 / 7,487 / 90.99%）已绑定 run |
| F-04 有效净值日单口径 | ✓ | ✓ | ✓ health/daily 报「有效净值日 2026-12-08（池口径 8,228 只，覆盖 90.99%…）」 |
| F-05 新基金永久排除 | ✓ | ✓ | ✓ unknown_lifecycle 99、no_nav_never 40 进分母并单列；新基金窗口 629 只（带净值 287） |
| F-06 缺口发现盲区 | ✓ | ✓ | ✓ 生产队列 2,098（1,486/473/139），gave_up 0 |
| F-07 阈值可用性 | ✓ | ✓ | ✓ 首轮冻结 42 条阈值、`freeze_status=frozen` |
| F-08 PIT | ✓ | ✓ | 部分：当日 `pit_provenance` pass（7,861 只 / 20,163 行）；历史日只到季度快照，recomputed 仍 block（有意） |
| F-09 备份 | ✓ | ✓ | ✓ 首轮自动备份 `20261208T230705-daily`（22m4s / 7,661,597,335B / verify ok / reports↔DB 同 gen95） |
| F-10 raw 证据身份 | ✓ | ✓ | ✓ original 91,440 / refetch 13；health 报 488 条缺失（重取 12 / 失败 8） |
| F-11 互斥 | ✓ | ✓ | ✓ `daily_lock` fence=1，run `daily-9c738d` 正常获取与释放（23:07:04） |
| F-12 空榜 | ✓ | ✓ | ✓ `enhanced_empty` 判合法空榜 warning，门禁 blocks `[]` |
| F-13 verify 联合校验 | ✓ | ✓ | ✓ 迁移后 `verify --db` ok=true |
| F-14 官方回滚 | ✓ | ✓ | 未触发；入口随镜像上线 |
| F-15/F-22 阈值批次绑定 | ✓ | ✓ | ✓ 首轮批次 `daily-2026-12-08-v11` 带 config 指纹 |
| F-16 健康双口径 | ✓ | ✓ | ✓ health/daily 200（warn 仅 gap 与 raw_evidence） |
| F-17 镜像卫生 | ✓ | ✓ | ✓ 生产容器即 rc13（122 文件与工作树全等），构建期 hygiene 通过 |
| F-18 文档矛盾 | ✓ | ✓ | — 文档项，随本轮修订 |
| F-19 跨源统计 | ✓ | ✓ | ✓ 首轮 `cross_sample-6e223a03833c536e` 1,415 行 / 93 交易日 / 不一致 0.07% |
| F-20 跨源告警 | ✓ | ✓ | ✓ health/daily `cross_source` ok（近 7 天 1,440 条 / 61 业务日 / 0.00%） |
| F-21 无人值守 | ✗ | ✗ | DEFERRED（Docker Desktop 随登录，本轮不改造） |
| F-23 历史毒化行 | ✓ | ✓ | ✓ 4 批全 NULL 行仍在库，加载侧三重防御生效（有意保留） |
| F-24 采集日期写旧 | ✓ | ✓ | ✓ 首轮 `stale_snapshot_date=0` |
| F-25 日期证据分级 | ✓ | ✓ | ✓ confirmed 0 / suspected 29 / undetermined 55；`ambiguous_equal_dates=4,692` 只计数不改判 |
| F-26 publication.context_id | ✓ | ✓ | ✓ gen95 `context_id=0e7bf9fc8c729c9ca404e2d7035924b6` 非空（gen94 保持 NULL） |
| F-27 心跳连接 | ✓ | ✓ | ✓ 首轮 daily 326.6s 全程无 `database is locked` |
| **F-28 调度器心跳停摆** | ✓ `run_with_beat` | ✓ BeatDuringJobTest 3 项 + 该文件 24 项 OK | ✓ 23:39 起 health/daily `scheduler` ok（心跳 7s），503 → 200 |
| **F-29 备份重复哈希** | ✗ 未改 | — | OPEN（性能项，功能正确） |
| **F-30 同日重复发布** | ✓ rc19（signature inputs + 采集后判定） | ✓ 真实 0050 副本 daily4 → publish_skip | 代码与隔离验证完成，**生产未生效**（rc13 仍在跑旧判定） |

**统计（36 项，Stage 6.2 rc22 时点）**：FIXED 33 / OPEN 1（F-29 性能）/ BY-DESIGN 1（F-34）/ DEFERRED 1（F-21）；F-31/F-32/F-33/F-35 代码已修但**未部署**（生产仍每日抛 NameError、F-30 第二层仍失效、周末快照日仍进同日判定）。生产生效列除 F-08（部分）、F-14（未触发）、F-21/F-29/F-30/F-34 外全部 ✓。

> 2026-12-09 追加 F-30（A 轨自然窗口暴露，P2，冻结期不改）。

## F-28 / F-29 明细

**F-28（P1，部署后暴露，已修）**｜现象：23:10 起 `/api/v1/health/daily` 503，唯一 fail 项「调度器心跳已 133 分钟未更新」（age 7,983s），而 scheduler 容器本身 healthy。根因：`deploy/docker/scheduler.py` 只在主循环迭代末尾写心跳；daily 子进程 326s + 自动备份 22m 全程阻塞主线程，心跳冻结在停机前 20:56:53。修复：`run_with_beat(job, beat_fn, *, interval=POLL_SECONDS)` 用守护线程每 30s 调 `beat(light=True)`（跳过查库），任务结束/异常即停并 join；daily 与两种备份都包起来。验证：`tests/test_docker_scheduler.py` 24 项 OK（新增 3 项）；rc12 生产切换后 health/daily 200、心跳 7s。

**F-29（P3，OPEN，性能）**｜`fund/fundana/backup.py:166-167` 在 SQLite 副本落盘后立即对整份 7.6GB 算 sha256，宿主 bind mount 上等于把 7.6GB 再读一遍（copy 23:07→23:19、hash 到 23:29），22m4s 里约一半是这次重复读。功能正确且 `verify()` 依赖该 sha；优化方向 = 拷贝时同步喂 hashlib。本轮按「不扩大范围」不改。

## 部署后新增决策项（不属缺陷）

1. **日常备份是否带 `--include-raw`**：当前调度器 argv 未带，raw.tar.gz 只在迁移前包（74,302,460B）。加一行即每日带 raw（+74MB / +1–2 分钟），默认未改，等用户定。
2. **备份外置目标**（NAS/异机）：能力已预留（`--out` 任意路径 + manifest `out_inside_production_volume`），目标未定。
3. **F-29 优化**：是否为 22 分钟备份做增量哈希。


**F-30（P2，2026-12-09 自然窗口暴露；Stage 6.2 已修，代码+隔离验证，生产未生效）**｜现象：gen95（12-08 23:01 补跑）与 gen96（12-09 07:30 自然窗口）的 `nav_as_of` 同为 2026-12-08，两次都 committed，门禁只给 `stale_publication` **warning**，不阻断。根因（已定位，非推测）：`daily.py` 的 controlled_skip 判定在**采集之前**执行，用的是上一轮快照覆盖率 7,771/8,754 = 88.77%（< 90% 门槛）→ 判定要跑；采集完成后按 bond 口径 7,502/8,228 = 91.18%，但有效净值日仍是 12-08。即**决策口径（快照/全池）与发布口径（bond/应披露池）不同源**。影响：多一次发布、覆盖率 +0.19pp、榜单成员基本不变（stable 56 / core 38 与 gen95 相同），不构成数据错误。处置：A 轨冻结期不改；下一小版本二选一 ——（a）把 controlled_skip 的覆盖率判据改成与发布口径同源（同一分母、同一 bond 过滤）；（b）采集后对「有效净值日未前进」二次判定为 controlled_skip。不构成数据错误。

**Stage 6.2 处置（选 b 并加强，已落盘 rc19）**：

1. 第一层——不再只看「有效净值日是否前进」，改为**采集/回补/计算全部完成后**用 `publish.signature` 比对四类业务输入指纹：`nav{date,rows,sha256}`（当日全量 unit_nav）、`universe{hash,size,covered}`、`metric{rows,max_end}`（**刻意不含 computed_at**，否则每次重算都误判变化）、`thresholds{batch_id,rows,created_at}`；无变化 → `stage=publish_skip / status=controlled_skip / reason=no_material_change`，不提交发布。合法修订（净值被上游修正、阈值批次变化）仍会发布，不会被「净值日期相同」一刀切掉。
2. 第二层（同日重复发布）——`signature.compute(business_date=nav_date)` 接入 daily；`diff()` 增 `inputs` 差异项。
3. **修掉的真实缺陷**：`input_digests()` 原先把 `universe.context_id` 计入指纹，而 `context_id = sha1("ctx|run_id|bd")` 每轮都变 → 同日重跑永远 `material_change`。隔离卷 p62 的 daily2 因此仍发布 gen98（`publish_precheck` 同时报 `duplicate_of_current`）。修复后 `input_digests` 的 universe 只留 `{hash,size,covered}`；`tests/test_publish_signature.py` 增 `test_context_id_change_alone_is_not_material`。
4. **验证（真实 0050 生产副本，rc19，无 --force）**：daily3 发布 gen99（旧格式签名与新格式不一致，预期）；daily4 → `publish_skip / reason=no_material_change / previous_generation=99`，DB `max(generation)=99 / count=98` 未新增；直接重算签名与已存一致（`46f3876b…`），把一只基金 `unit_nav +0.0001` 后签名变化且 `diff.changed=["inputs"]`。
5. **生产生效状态**：✗ 未部署（生产 rc13 仍是旧判定；F-32 的 `signature_error` 也在生产持续发生）。

## Stage 6 追加（2026-12-09，B 轨发现，不影响 F-01…F-30 判定）

| 发现 | 级别 | 内容 | 归属 |
|---|---|---|---|
| 缺口队列饥饿 | P2 | `ops_health.take_gaps` 按 `priority, gap_date, attempts, fcode LIMIT 200`，`missing_on_as_of`(1/5) 与 `never_nav`(50) 占满配额 → `historical_gap`(20) 1,486 行 attempts 恒 0 | Stage 6 §7.3，待用户确认是否修 |
| 伪缺口 99.06% | P2 | `historical_gap` 1,472/1,486 行是周披露基金的非披露日（相邻净值间隔中位数 7 天）；腾讯/蛋卷在同样日期同样无数据（0/48） | Stage 6 §7.2 |
| 覆盖率口径 | P2 | 朴素 92.66% vs 按披露节奏有效覆盖 98.66%；未覆盖 594 只中 502 只 last_nav 在 7 天内 | Stage 6 §8 |
| EID 披露时刻 | 不可验证 | `uploadDate`/`importDatetime` 实测为空 | Stage 6 §4 |
| **F-31 中债基准静默停更** | **P1** | `Fetcher.post_form` 用了未声明的 `raw_origin`/`raw_replaces` → 每次 chinabond 采集抛 `NameError`，被 `collect_index` 兜成"某源失败"，上游真实错误（HTTP 405）也被掩盖；`CBC_CFZS_00` 停在 2026-12-07（6,234 行），门禁 `benchmark_index` 只在 >10 天时告警，10 天内完全静默 | 已修（工作树）+ test_fetch_cache 3 项；**未部署** |

## F-32 / F-33 / F-34 / F-35 明细（Stage 6.1，2026-12-09）

**F-32（P1，已修未部署）｜F-30 第二层从未生效**：`fund/fundana/publish/signature.py` 的 `board_members()` 只查 `screen_board_member`，而该表在生产与迁移后的库里**都不存在**（榜成员在 `screen_pick`，列 run_id/board/rank/fcode）。于是 `signature.compute` 恒抛 `sqlite3.OperationalError: no such table`，被 daily 记成 `signature_error`，F-30 的"同日无实质变化就 controlled_skip"永远不触发。
- 证据（隔离集成 rc14，10:01/10:0x）：daily_first → gen95；daily_second **status=success，无 reason、无 controlled_skip** → gen96，precheck 只报 `duplicate_of_current` warning，gen95/gen96 榜单 diff 为空。这与生产 12-09 07:30 的重复发布同形态。
- 修复：`board_members` 先查 `screen_board_member`，`sqlite3.OperationalError` 时回退 `screen_pick`（生产路径）。测试 `tests/test_publish_signature.py` 9 项（新增 `test_board_members_fall_back_to_screen_pick`）。
- 残留：F-30 第一层（采集前用快照覆盖率做跳过判定，分母与发布口径不同源）仍未改，属下一小版本决策项。

**F-33（P2，已修未部署）｜非交易日快照日期被当成日期错位**：生产批次 `daily-b03e4513f241c4ae` 的 28 条 `date_shift` 抽样 20 条里，**9 条 `date_a` 是周六/周日**（2026-09-27、2026-03-08×2、2026-03-01、2026-04-26×2、2026-10-11、2026-06-27、2026-09-12）。非交易日不可能有正式净值 → 根因是 E3 快照的 MM-DD 字段本身不可用，不是"数值属于另一交易日"。EID 复核：这 20 条里 9 条官方有该日披露行但无净值、10 条官方窗口内没有该日、1 条为货基形态（shareNetValue 恒 0.0000）。
- 修复：`fund/fundana/validate/cross.py` 在 `check_daily` 加前置判定——`date_a` 非交易日且非货币基金 → `status=undetermined`、`basis=non_trading_snapshot_date`、`reason=snapshot_date_not_trading`，不再参与同日比较与 alt 命中。测试 `tests/test_validation_batch.py` 新增 `test_weekend_snapshot_date_is_unverifiable`（16 项全 OK）。
- 配套：`ALT_WINDOW_DAYS=10` 窗口，跨年同月同日同值（如 2016-09-27 的 1.0000）不再算命中。

**F-34（P2，Stage 6.2 定性为 BY-DESIGN，非缺陷）｜publication tracker 指针语义**：隔离集成曾观察到 gen96 的 `prev_publication_id` 指向 gen94，而它 supersede 的是 gen95。生产只读核对（`screening_snapshot` / `screening_tracker_event`）：gen96 的全部事件 `prev_publication_id=48069f31…(gen94)`，`tracker_top.appearances=16` 与 `snapshots_total=16` 相等（未被同日重发灌水）。

结论：`prev_publication_id` 的语义是**「上一不同业务日（净值日）的快照」**，不是「上一代 publication」。gen95 与 gen96 同为 nav 12-08，按业务日只保留最后一份，因此 gen96→gen94 合法。代码依据：`fund/fundana/tracker.py` 的 `_rebuild()` 按 `business_date` 去重（`by_date[snap["business_date"]] = snap`，后写覆盖前写）、`_apply_snapshot()` 的 `prev_id = prev["publication_id"]` 取上一份 kept 快照。

处置（rc19 已落盘）：`_apply_snapshot` docstring 写明该语义；两条事件 `detail_json` 增 `prev_basis`（`prev_business_date_snapshot`/`none`）与 `prev_business_date`，使「上一发布版本」与「上一交易日版本」在数据层可区分；`tests/test_tracker.py::test_event_records_prev_basis_and_business_date` 覆盖。同日多次发布不虚增持有天数/换手率/连续入榜次数的证据见 `production_acceptance_log.md` §8（gen95 与 gen96 六榜成员完全一致，entered=left=0）。

## F-31 明细（Stage 6.1 隔离测试发现的生产缺陷）

**现象**：隔离 daily（rc14 + 工作树，2026-12-09 10:01）的 `index` 阶段 `ok=false`，`chinabond` 段 `{"status":"exception","error":"name 'raw_origin' is not defined"}`。同一形态在生产 12-09 07:30 的 `run_stage`（run `20261209T073001-daily-bf3406`，seq 3）里一模一样 —— 也就是说 **rc13 生产每天在同一个地方失败**。

**根因**：`fund/fundana/fetch/http.py:204` 的 `post_form()` 签名没有 `raw_origin`/`raw_replaces`，但函数体第 247/259 行把它们传给了 `db.put_raw(..., origin=raw_origin, replaces_sha=raw_replaces)`（这两个参数是 F-24 给 `get()` 加 raw 身份时引入的，只改了 `get`）。POST 成功路径与 >=400 路径都会抛 `NameError`：

- 成功路径 → 整批数据丢弃，`CBC_CFZS_00` 不更新；
- 错误路径 → 真实 HTTP 状态被 `NameError` 掩盖，`source_state.last_error` 留下的是 `HTTP 405`（`GET` 该 URL 才 405），让人误判为接口下线。

**生产影响**：`market_index_daily` 里 `CBC_CFZS_00` 6,234 行、最新 2026-12-07，`source_state` 显示 `last_success_at 2026-12-07T21:30:57`、`consecutive_failures 4`。基准冻结 → 报告第 6 节只能用 ETF 参考；`gate.benchmark_index` 是 warn 且阈值 10 天，所以 12-08/12-09 两轮都显示 `pass`（"距 1 天"），**静默**。

**修复**：给 `post_form` 补 `raw_origin: str = "original"` / `raw_replaces: str | None = None` 两个关键字参数并透传；新增 `tests/test_fetch_cache.py::PostFormOriginTest` 3 项（签名含两参 / 成功路径把 origin 落进 `raw_object` / 405 时 status=http_error 且 http_status=405，不再被 NameError 掩盖）。宿主实测（`.hashtmp/cb_smoke.py`，临时库 + 真实网络）：`business_ok=True`、155,238 字节、解析 6,235 行、2002-01-04…2026-12-08。

**同类扫描**：`audit/2026-12-api-audit/stage6/undef_scan.py`（作用域感知的未定义名扫描）对 `fundana/` + `deploy/docker/` 共 134 个文件跑出 **0 个**同类问题（`undef_scan_result.txt`）。它抓不到 F-31 的原始形态（因为 `raw_origin` 是 `get()` 的参数），但能证明没有第二处"名字根本没定义"的漏洞。

**处置建议**：随下一次小版本部署；部署后首轮 daily 会把 2026-12-08 起的缺口补齐（该接口一次返回全历史 6,235 行，不需要单独回补脚本）。


**F-35（P1，代码已修，未部署）｜publication generation 只信 reports 卷**：`publish/commit.py` 原来只读 `publication_state.json` 的 generation 再 +1。reports 卷为空或丢失（只恢复 DB、换新卷、演练卷）时从 0 起算，于是 DB 里已有 94 代的库写出 `generation=1`，`publish_verify` 立刻报 `generation_mismatch: state=1 db=94` 并让整轮 daily exit=1（隔离卷 iso62 实测）。修复：DB `MAX(generation)` 与 state 取最大值 +1，返回值增 `generation_source`/`state_generation_gap`。验证：`tests/test_publish_generation.py` 3 项；iso63 端到端无 `--force` daily 发布 gen95 `dc416a58891a40b8976e4bfe9f893ebd`、`publish_verify` ok、problems=[]。

## Stage 6.2 增补证据（2026-12-09 14:20–15:05，rc19，均未部署生产）

| 项 | 结果 | 产物 |
|---|---|---|
| TX-01 容灾影子（350 只 / 9 请求 / 0 失败） | screening **200/200 同日同值、mismatch 0**；missing_on_as_of 60/60 值早于当日、never_nav 40/40 无行 → **同日缺口可补 0**；p50 142ms | `stage6/tx_shadow_result.json`、`tx_shadow_analysis.json` |
| TX-03 长历史缺口回补（38 请求 / 0 失败） | 18 只 / 46 个真实缺口日 **可补 0**；缺口日腾讯同样无数据（例 006045 数据到 12-08 但 12-07/04/03/02 缺失）→ 未披露而非渠道缺失 | 同上 |
| 全量状态包演练（rc19，含 reports+raw+state） | 14:00:43→14:24:30（**1,427s**）、**8,338,282,777B**、DB gen99 / schema 0051 / quick_check ok、reports gen99 `consistent_with_db=true`、`out_inside_production_volume=false`；`--verify` **ok=true / problems=[]** | `fund/backups/20261209T140043-rc19-rehearsal/`、`.hashtmp/p62_verify.log` |
| 0051 缺口重分类（生产副本，可复现） | 2,087 行 → not_expected 1,362 / not_due 510 / due 215；旧排序 top200 = missing 200 / historical 0 / never 0；新配额两轮消费 215 = 110/57/48 | `stage6/gap_reclass_result.json` |
| 候选镜像差异 | rc16→rc17 仅 `fundana/validate/cross.py`；rc18→rc19 仅 `fundana/publish/signature.py`；rc17→rc19 共 9 文件 | `reports/archive/stage6/stage6_production_readiness.md` §2.1 |
| 状态包隔离恢复（新卷 `fundana-p62-restore`） | `ok=true / problems=[]`；restore_s **795.7** / db_copy_s 601.5 / reports_extract_s 4.1 / state_extract_s **1.9**；recovery_point gen99 / nav 12-08 / schema 0051 / reports_generation 99 / `reports_consistent=true`；report_files **8,873**；startable true | 本表同源命令，见 readiness §3.2 |
| 恢复体真实 HTTP（rc19，18091） | 10 接口：9 个 200；`health/daily` 503 的**唯一 fail 项 = scheduler 心跳未更新**（隔离容器无调度器），run/nav/publish 均 ok；`publications/current` 200 = `05d7f6d7…`、`report/current` 200 = run `20261209T135646-screen-54a57e`、`universe/coverage` bond_funds 9,215 | readiness §3.2 接口表 |
| 迁移原子性 / 失败恢复（F-36，rc21 引入 / rc22 复证） | 真实 8GB 副本复位 0050 → rc21 `bootstrap --migrate` **1.081s**、rc22 **1.125s** 应用 0051、四列+索引回归、行数 2,113 不变、`verify --db` ok；再跑 `迁移: 无新增`；失败注入 `duplicate column name: y` 后 `t_bad_mig` 不存在、`schema_migration` 无 0099、行/列/quick_check 全不变 | `tests/test_migration_atomic.py` 7 项（含调用方事务内不嵌套）；readiness §3.5 |
| 备份镜像身份记录（m08764 §二.3） | `compose.yaml` 注入 `FUNDANA_IMAGE`/`FUNDANA_IMAGE_ID`（默认 unknown），manifest `app` 段记录；新增单测 `test_manifest_records_image_identity_from_env`（`test_batch_e` 45 项 OK） | `fund/compose.yaml`、`fund/tests/test_batch_e.py` |
| compose 镜像可覆盖（m08764 §三.3） | `image: ${FUNDANA_IMAGE:-fundana:1.0.2}`；`docker compose config` 默认渲染 3 处 `fundana:1.0.2`，`FUNDANA_IMAGE=fundana:1.0.2.1` 渲染 3 处 1.0.2.1 | 实测输出，见 readiness §5 |

**F-29 仍未关闭（OPEN，性能）**：本轮在真实规模上量化了代价 —— 8.34GB 状态包的 `backup --verify` 单次要重读全量（sha256 + DB quick_check），宿主 bind mount 上约 11 分钟；`restore` 内部还会再 `verify` 一次，等于恢复前多读一遍。功能正确、结果是可用的，但耗时属性能项，未在本轮优化。

## Stage 6.3 三态记录（2026-12-09 17:15，rc26，未部署生产）

| ID | 代码实现 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- |
| F-30 第一层 | ✓ `daily.previous_effective_date` 取 `runcontext.latest_published` 的 nav_as_of | ✓ gen96 副本两次 `controlled_skip / no_new_effective_date`（prev_effective 2026-12-08，source=run_context） | ✗ rc13 仍用 freshness 口径 |
| F-37 有效日分母 | ✓ `universe.py:259-278` eligible 分母 | ✓ 隔离副本 nav_as_of 由 12-04 变 12-09；test_batch_c 新增用例 | ✗ 生产仍 12-04 |
| F-38 日期对齐 | ✓ 根因 F-39 已修（`collect.py::_snapshot_label_shift`） | ✓ rc27 回放 22.15%→0.38%、发布成功 | ✗ 生产仍 rc13 |
| F-39 快照标签超前 | ✓ `collect.py::_snapshot_label_shift` + 4 项测试 | ✓ rc27 回放无 12-09 行、gen95 发布成功 | ✗ 生产仍 rc13 |
| F-31 中债指数 | ✓ `http.post_form` 补 raw_origin | ✓ 隔离 daily `chinabond ok=true` 6,235 行 | ✗ 生产 index 仍 `name 'raw_origin' is not defined` |
| F-32/F-33 | ✓ | ✓ signature board_sizes 8 榜非空且 sig_equal | ✗ |
| F-35/F-36 | ✓ | ✓ generation 取 DB/state 最大值 + 硬拦截；迁移单事务 | ✗ |
| 0052 迁移 | ✓ | ✓ 真实 0050 副本 0051+0052 应用、幂等；0045 副本一次应用 7 个 | ✗ 生产 schema 0050 |

> 结论：本轮所有 FIXED 项的生产生效列均为 ✗。对外材料不得表述为「生产已修复」。


---

## Stage 6.4 更新（2026-12-09 21:20，rc30）

**统计口径（44 项 = F-01…F-44；Stage 6.4 历史口径，已被 Stage 6.5 的 45 项取代）**：**FIXED 37 / OPEN 4（F-29、F-42、F-43、F-44）/ BY-DESIGN 1（F-34）/ BY-ROOT-CAUSE 1（F-38）/ DEFERRED 1（F-21）**。按用户 §十六.11 的要求，F-38 不再单列为独立成果：它是 F-39 的症状，F-39 修好后同一回放不再出现，故记 BY-ROOT-CAUSE，**不计入 FIXED 数**。

### F-39 的实现已被本轮取代（总表该行描述作废）

总表 F-39 行写的「`_snapshot_label_shift`（样本≥50、相等比例≥60% → 按 showday[1] 写）」是 **Stage 6.3 的批次比例方案**，已在本轮 19:22 被替换。原因正是用户 §5.2 指出的风险：批次比例会把「70% 未披露 + 30% 已披露」整体回退，把已披露的 30% 写到昨日。

现行实现（`fundana/collect.py`）：

1. **批次三档 verdict**（`_snapshot_write_verdict`）：用 cur/prev 双字段对 `canon[showday[1]]` 的交叉命中判 normal / suspect / unknown；normal 要求 prev≥0.90 且 cur≤0.60；混合披露（两档都高或都低）→ unknown，**整批不写**。
2. **行级过滤**（批次 normal 之后）：`cur == canon[showday[1]]` 且 `prev != cur` ⇒ 该只未披露，`laggard_skipped` 不写今日；平盘但已披露（cur、prev 都命中参照）仍写。
3. **写策略显式化**：`write_policy=label_verified | deferred_unverified_label`；不写时 nav_date 回落 showday[1]、`deferred_rows` 记延后行数。
4. **测试**：`tests/test_collect_snapshot_labels.py` 19 项（覆盖 §5.4 的 16 个场景 + 平盘噪声）。
5. **隔离证据**：12-09 20:07 实时（披露 28.6%）→ 只写 4,157 行已披露；12-08 真实 raw 回放 → verdict normal、written 7,760、laggard_skipped 2、coverage 91.2%；事故形态 raw `3b558e01…` → `labels_ahead_of_values` 整批不写。

**F-39 三态**：代码 ✓（19:22）／隔离验证 ✓（19 项测试 + 三组真实 raw 回放）／**生产生效 ✗**（生产仍 rc13，无任何快照守卫）。

### 新增缺陷

| ID | 级别 | 缺陷 | 状态 | 证据 |
| --- | --- | --- | --- | --- |
| **F-40** | P1 | 备份不一致时无重试、无失败语义：raw63（DB gen94 / reports gen95）会作为「成功备份」被 latest/prune/restore 采用 | FIXED | `backup.create()` 不一致 → manifest `valid=false` + `FAILED`；`cli.cmd_backup` 重试一次后 `return 1`；`is_valid/latest/prune_old/verify/restore` 全部排除；`scheduler.run_backup` 写 `last_backup_exit` 参与健康判定 |
| **F-41** | P1 | `restore()` 只还原 DB/reports/state，**不还原 raw.tar.gz**：备份声明含 raw，恢复后 raw 目录为空 | FIXED | rc29 实测 `raw_files=null / raw_bytes=null / raw_extract_s=null`；rc30 同一份备份 `raw_files=930 / raw_bytes=90,412,050 / raw_extract_s=0.6`；空 tar 另报 `raw_tar_empty_after_restore`；`tests/test_batch_e.py` 2 项 |
| **F-42** | P1 | 部分披露窗口的可用性问题：21:30 时快照标签=今日、多数基金值仍为昨日 → `alt_hits` 命中另一交易日 → `date_shift_suspected` 411 行 → date_issue 6.61% > 5% → `publication_blocked: validation_date_alignment`。canonical 未被写错（F-39 已挡住），但 21:30 窗口会长期失败 | **OPEN** | 场景 A（真实 0050 副本）20:00/20:07 两次 daily 均 failed；batch `daily-39ec405841085860`：nav_rows 8,703 / comparable 7,795 / date_issue 575（suspected 411 + undetermined 164）/ missing 333 / mismatch 0 |
| **F-43** | P2 | `input_digests` 的 nav 摘要只取 nav_as_of 当日，但 `universe.covered` 随当日新增行变化 → 同日重跑可能因极少量行差异重发（boards 相同，只报 `duplicate_of_current` warning）。缺「多少行/多少只算实质变化」的阈值 | **OPEN（观察）** | 场景 B：RUN B1 covered 7,771 → RUN B2 covered 7,773（+2 只 12-08 净值）→ `material_change/changed=["inputs"]` → gen96；tracker entered/held/returned/exited 与 B1 完全一致（5/32/19/16），无虚增 |
| **F-44** | P2 | 关闭来源后指标残留：删除 213907 的 508 行 `dj_nav` 净值后重跑，`fund_metric` 仍有 9 行（computed_at 21:04:06），metrics 阶段 `skipped_no_nav` 不清理旧行 | **OPEN** | 隔离实测：删除后 `nav_213907=0` 而 `metric_213907=9`；当前被池语义（no_nav_never 不进筛选）挡住，但缺硬约束 |

### 生产暴露补记（2026-12-09 21:30，rc13）

**F-37 在生产已实际造成窗口失败，不再只是"未部署的理论风险"**：run `20261209T213002-daily-c27253` failed / `publish_exception`；12-09 覆盖 7,710/8,742 = 88.19% < 90% → 有效净值日回退 12-04 → `publication_older_than_current` 拒绝发布。gen96 未变、数据未被污染（按 prev 字段分类 6,678 已披露 / 1,059 真实平盘 / 38 无 cur / 2 异常）。

该失败**不是新缺陷**，是 F-37 根因的生产表现；F-37 的"生产验收"列因此从"未发生"升级为"已发生且失败"。这也把"部署 rc30"从纯风险动作变成修复手段之一（但部署本身仍需 0052 迁移与维护窗口批准）。详见 `audit_report.md` §12.1 与 `production_acceptance_log.md` §15。

### 三态记录（Stage 6.4，2026-12-09 21:20）

| ID | 代码实现 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- |
| F-39 快照日期守卫 | ✓ collect.py 19:22 | ✓ 19 项测试 + 三组真实 raw 回放 | ✗ 生产 rc13 无守卫 |
| F-40 备份失败语义 | ✓ backup/cli/scheduler | ✓ raw63 被标 invalid + rc=1 | ✗ 未部署 |
| F-41 restore 还原 raw | ✓ backup.py 19:52 | ✓ rc30 restore 930 文件 / 90.4MB | ✗ 未部署 |
| F-42 部分披露阻断 | ✗ 未改（需决策） | ✓ 已复现（6.61%） | ✗ 生产 21:30 将同样阻断 |
| F-43 签名阈值 | ✗ 未改（观察） | ✓ 已复现（+2 只 → gen96） | ✗ — |
| F-44 指标残留 | ✗ 未改 | ✓ 已复现（9 行残留） | ✗ — |
| F-30 同日修订不误跳 | ✓ daily.py 19:46 | ✓ SameDayRevisionTest 3 项 + A2 skip 语义 | ✗ 未部署 |
| F-37 有效日口径 | ✓（Stage 6.3） | ✓ 生产只读实测 91.18% 不变 | ✗ 未部署 |
| F-29 备份哈希性能 | ✗ | 量化：7.77GB sha256 约 13 分钟 | ✗ 暂缓 |

### 本轮不重新打开的项

F-01…F-28、F-30…F-37 本轮无新反证，维持原状态；F-08 的「完整历史 PIT」仍属暂缓（`fund_metric_snapshot` 无真实历史，不得宣称完整 PIT）。F-34 保持 BY-DESIGN。F-21 保持 DEFERRED。

## Stage 6.5 更新（2026-12-10 08:02–，m11498）

> 三态口径：**代码实现 / 隔离验证 / 生产生效**。Stage 6.5 的生产生效列仍全部为 ✗ —— 本轮未部署、未迁移生产、未做生产写；生产当前仍是 rc13 + schema 0050。

### 新增与状态变化的项

| ID | 级别 | 事实 | 本轮变化 | 证据 |
| --- | --- | --- | --- | --- |
| **F-37** | P0 | rc13 有效净值日仍会回退：12-09 覆盖 7,815/8,742 = 89.40% < 90% → 回退 12-04（95.08%）；12-10 08:00 窗口因此 skipped | **代码已补「日期下界」+「指标前断言」**：`runcontext.build(not_before=最新已发布 nav_as_of)`、`universe._effective` 跳过更旧日期、`daily._run_inner` 在 metrics 前判 `candidate < published` → controlled_skip `candidate_before_published` | 事故重放（productive B1 原始响应 sha 781511db…）：eligible 分母下 12-09 = 7,708/8,377 = **92.01%** → 新代码选 12-09，**不再回退 12-04**；旧口径 `should_disclose` 全量分母才有 88.17% 回退形态。tests 4 项 |
| **F-42** | P0→决策 | 21:30 类窗口的可用性阻断。用户 m11498 决定不用"not_yet_disclosed 排除分母"（方案 A），改用**方案 D：采集时点 / 来源日期 / 目标净值日期 / 发布资格分离** | **已实现**：`daily.pending_disclosure_decision(ctx, snap, published_nav, floor=0.50)`；只有「最新候选日 ≥ 已发布日」且「覆盖率 ≥ pending_floor 但 < publish_min」时返回 `defer=True` → `status=deferred_pending_disclosure`（skipped，保留 publication，等下一窗口）；覆盖率 < floor 或快照不健康 → 仍判真实故障 | tests 6 项（含 eligible 分母、合格日不 defer）；重放里 12-09 92.01% > 90% → `no_deferral_needed`，说明它只在"确实差一点"时延后，不影响正常发布 |
| **F-39** | P0（含残留） | 三连平盘不可辨识（今日已披露但三天同值 vs 未披露仍返回旧值，上游响应完全一致） | **已收口为行级证据**：新增 `fund_nav_daily.date_evidence`（迁移 0053）：`change`（值变了）/ `flat_unproven`（cur=prev=base，无日期证据）/ `unproven_no_reference` / `prev_pair` / `legacy`；写入仍保留原值但**不把 flat_unproven 当已证实披露**；门禁 `date_evidence` check（warn>0.25 / block>0.85）；`showday[0] > business_date` → `future_label` 拒写；`showday[0] < business_date` 且无参照 → `label_previous_day_unverified`（可补上一交易日） | 真实事故响应：change 5,371 / flat_unproven 2,328 / no_reference 9 → **unproven_ratio 0.3032**；tests 30 项（含 future_label、平盘、上一日标签、周末数值命中仍只判 suspected） |
| **F-44** | P1 | 撤源后旧指标残留 | **已实现失效链**：迁移 0054 `fund_metric_invalid`（整行归档 + invalid_at/reason）；`metrics/consistency.py`（missing_input_rows / sig_mismatch_rows / archive / repair / sweep）；daily metrics 之后跑 sweep；门禁 `metric_input_integrity` block | DJ 撤源实测：archived 508 → sweep `stale 9 / input_row_missing / archived 9` → 指标 0 行；TX 撤源 20 只 → `stale 20 / nav_sig_mismatch / archived 20 / recomputed 2`；tests 6 项 |
| **F-10** | P1 | raw 历史证据大范围缺失 | **口径收窄**：生产 raw 目录 910 文件 / raw_object 91,973 行 / 净值引用 8,738 个不同 SHA，其中 8,051 个缺文件（92.14% 按 SHA 计，不是行数）；`provenance_integrity` 只查 `raw_object` 行存在，**不校验文件与内容哈希** → 不得称"原始证据完整"；本轮新增采集（DJ 508 行 / TX 40 只 / 影子 118 文件）都能回查 raw_object 且 raw_missing=0 | 历史缺失列 **OPEN（历史遗留，不阻塞）**；新增采集防护 **FIXED**；DJ 融合所在卷只恢复 DB 无 raw 目录 → 文件级证据在该卷不可得（如实记录） |
| **F-30 / F-43** | P1 / P2 | 发布前 `same_day_revisions` 只看 revision 表；签名只覆盖 nav_as_of 当日 | 本轮核查结论：`same_day_revisions` 依赖 `fund_nav_revision`，缺表/异常返回 0 会**误触发 controlled_skip**；签名已含 universe/metric/阈值输入指纹（F-30 第二层）。**F-43 维持观察**：覆盖 7,771→7,773 属真实输入变化，不是缺陷；不采用固定 0.5% 阈值 | 见 §7 与 stage6_audit_report Stage 6.5 |
| **F-31** | P1 | 生产 index 阶段 chinabond `name 'raw_origin' is not defined` | **定性为 rc13 独有**：rc13 镜像 `fetch/http.py` 的 `post_form` 缺 `raw_origin/raw_replaces` 形参但函数体在用 → 每个 200 的 POST 都抛；工作树与 rc31/rc32/rc33 已含该形参并有 3 项测试 | rc32 隔离 daily `index` 阶段 `chinabond ok=true 6,235 行` |
| **F-45** | P1 | 备份「假成功」：`cfg.report_root` 指向符号链接时 `tarfile.add()` 不跟随根链接 → `reports.tar.gz` 仅 243B（内容是绝对路径链接）而 manifest 仍 `valid=true`；`restore` 抛 `tarfile.AbsoluteLinkError`，即**既不能恢复又看起来正常** | **已修** `fundana/backup.py`：`create()` 先 `resolve()` 再 tar + 统计 `refiles`，manifest 写 `reports.file_count` 与 `consistency.reports_empty`，`valid` 追加 `refiles>0`；`verify()` 报 `reports_archive_empty`（判断挪出 generation 分支）；`restore()` 捕获 `tarfile/OSError` → `reports_restore_failed`、0 文件 → `reports_restore_empty`、`restored != manifest.file_count` → `reports_file_count_mismatch` | 体积卷实测：一致备份 `reports.tar.gz 58,649,033B / file_count 8,293 / consistent_with_db true`，restore 出 8,293 文件、8 接口全 200；注入 reports.generation=97 时 verify 报 `reports_db_generation_mismatch`、restore `stage=verify` 拒绝。tests：`test_empty_reports_archive_is_invalid` + `test_symlinked_reports_root_is_dereferenced`（Windows 宿主无建链权限 skip） |

### 三态记录（Stage 6.5，2026-12-10）

| ID | 代码实现 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- |
| F-37 日期下界 + 指标前断言 | ✓ universe/runcontext/daily | ✓ tests 4 + 事故重放（选 12-09 92.01%） | ✗ |
| F-42 采集与发布分离（方案 D） | ✓ daily.pending_disclosure_decision | ✓ tests 6 + 重放 `no_deferral_needed` | ✗ |
| F-39 行级证据 + 标签守卫 | ✓ collect/migrations 0053/gate | ✓ tests 30 + 真实 raw（unproven 0.3032） | ✗ |
| F-44 指标失效与撤源重算 | ✓ metrics/consistency + 0054 + gate | ✓ DJ 508 撤源 / TX 20 撤源 | ✗ |
| F-31 POST raw 形参 | ✓ fetch/http.py | ✓ TestPostFormOriginTest 3 | ✗（生产 rc13 仍报错，靠 tx_index 兜住） |
| 融合层 DJ-03 | ✓ navfusion + registry dj_nav_paged | ✓ 真实 508 行 → 指标 9 周期 → 撤源 → 再启用幂等 | ✗（隔离库） |
| 融合层 TX-01 | ✓ navfusion tx_nav 分支 + parser tx_nav | ✓ S1–S7 真实请求闭环 | ✗（隔离库） |
| 备份一致性/恢复 | ✓（Stage 6.4 F-40/F-41 已有） | ✓ 本轮并发触发 + 错配注入 + 恢复启动 API（见报告 §11） | ✗ 未部署 |
| F-45 reports 符号链接/空归档 | ✓ backup.py create/verify/restore | ✓ 体积卷 8,293 文件备份→恢复→8 接口 200；tests 2 项 | ✗ 未部署 |
| 隔离无 force daily（生产副本） | ✓（候选 rc32） | ✓ run `20261210T083117-daily-7d0820` success 443.3s / 28 阶段全 ok / nav 12-09 / gen97 / `publish_verify ok` | ✗ — |

**统计（Stage 6.5，45 项 = F-01…F-45，逐行相加 = 45）**：**FIXED 37 / PARTIAL 2（F-10 新增防护已修但历史缺失未清；F-39 行级证据已落但 flat_unproven 仍占 canonical 行位）/ OPEN 2（F-29 性能、F-30 revision 表依赖）/ 观察 1（F-43，非缺陷，业务语义未定）/ BY-DESIGN 1（F-34）/ BY-ROOT-CAUSE 1（F-38，并入 F-39，不计 FIXED）/ DEFERRED 1（F-21）**。

> 与 Stage 6.4 的差异说明：Stage 6.4 写 **FIXED 37**，其中 F-39 记 FIXED、F-10 记 FIXED；Stage 6.5 按用户 §九 要求把它俩降为 **PARTIAL**（F-10 不得无条件 FIXED；F-39 残留未清就不能算完全修复），F-42/F-44 由 OPEN 转 FIXED，F-30 由 FIXED 退回 OPEN（`same_day_revisions` 依赖 `fund_nav_revision`，缺表/异常返回 0 会误触发 skip，本轮未修）。**行数守恒**：37 + 2 + 2 + 1 + 1 + 1 + 1 = 45。**Stage 6.5 收尾追加 F-45**（备份 reports 符号链接/空归档的假成功，已修并实测，计入 FIXED）。
**三态纪律**：以上 FIXED 的生产生效列**全部为 ✗**（除 F-08 部分、F-14 未触发、F-21/F-29/F-30/F-34）——本轮未部署，对外不得表述为"生产已修复"。

### 数字纪律（本轮新增）

* 21:30 事故的净值写入 7,710（rc13 实跑）与重放 7,708（新代码，2 只 laggard 边界差异）是两个数字，不得互换；覆盖率 7,710/8,742 = 88.19%（21:30 时点）与 7,815/8,742 = 89.40%（12-10 早间）分属两个时点。
* 25,179 是 `fund_metric_daily` 中 as_of=12-04 的行数；21:36–21:38 被重写的是 **`fund_metric` 当前指标表**（12-04 行 4,356 → 74,331，其中 69,975 为新增键、3,041 行值变、1,315 行仅身份变）。两者不可混为"25,179 条被改值"。
* EID「293 条 / value 205」是记录级历史统计；本轮复核的 `eid_evidence` 是**文件/窗口级 74 行**（value 26 / date_only 45 / no_record 3），两次导入 74→74 幂等。


---

## Stage 6.6 更新（2026-12-10 13:10，生产 1.0.3 / rc38 `sha256:709bc960…` / schema 0055）

本轮**实际部署**，故三态表中的"生产生效"列首次对多数项转为 ✓。逐项变化如下（未列出的项沿用 Stage 6.5 状态）。

| ID | 级别 | 本轮变化 | 代码实现 | 隔离验证 | 生产生效 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| F-31 中债指数 POST 缺 `raw_origin` | P1 | 部署后生产 index 阶段 `ok=true`，`chinabond` `{"ok":true,"rows":6236,"first":"2002-01-04","last":"2026-12-09"}`（run `20261210T124419-daily-44371a`） | ✓ | ✓ | ✓ | **FIXED（生产已验证）** |
| F-37 有效净值日可回退 | P0 | 12-09 覆盖 89.42% 时生产 daily **不再退到 12-04**，改为 `deferred_pending_disclosure`；`not_before=latest_published.nav_as_of` + 指标前断言 | ✓ | ✓ | ✓ | **FIXED（生产已验证）** |
| F-39 未证实日期写入 | P0 | 行级证据分级 + 未来标签拒写 + 只升不降；生产 12-09 行 `flat_unproven` **0**（原 2,352），`provider_dated` 2,362（腾讯自报日期证实 2,302 条） | ✓ | ✓ | ✓ | **PARTIAL**（57 行 legacy NULL 未回溯；`change`/`prev_pair` 仍是间接证据） |
| F-42 采集与发布资格分离 | P0 | 全量 90% 门槛与选日口径分离；生产 12:44 轮正确 `deferred_pending_disclosure`，保留 gen 96 | ✓ | ✓ | ✓（等待路径） | **FIXED**（正常发布路径在受控场景验证：gen 97 / 29 阶段 / 100% 覆盖） |
| F-44 指标失效与撤源重算 | P0 | 生产 `repair-metrics --as-of 2026-12-08` 执行：archived 75,546 / recomputed 8,394 / failed 0；end_date 12-08 = **70,416**（事故后为 9）；`fund_metric_invalid` 296,100 行 | ✓ | ✓ | ✓ | **FIXED（生产已验证）** |
| F-45 / metrics NULL 证据 | P1 | 生产修复暴露：`date_evidence IS NULL` 被三值逻辑整行滤掉 → 指标终点退到 12-07。`COALESCE` 修复 + 回归用例 | ✓ | ✓ | ✓ | **FIXED** |
| F-30 同日重跑跳过判定 | P1 | 复核 `same_day_revisions` 异常路径不再默认"无变化"；本轮生产未触发跳过分支 | ✓ | ✓ | 未触发 | **FIXED（隔离证据）** |
| F-09 备份一致性 | P1 | 迁移前状态包 8.16GB 含 raw，`verify` ok=true；不一致包写 FAILED_MARKER 且不被 `latest`/`restore` 选中 | ✓ | ✓ | ✓ | **FIXED** |
| F-13 联合校验 | P1 | 部署后 `verify --db` ok=true；恢复卷同样通过 | ✓ | ✓ | ✓ | **FIXED** |
| F-14 向前重发 | P1 | 本轮未使用（无回滚触发） | ✓ | ✓ | 未使用 | FIXED（代码） |
| F-10 raw 证据 | P1 | 新增文件级核对 `navfusion.raw_evidence`（解压后哈希比对）；8,051 个历史 SHA 缺失仍单独告警 | ✓ | ✓ | 部分 | **PARTIAL**（历史残留） |
| F-21 Docker Desktop 随登录 | P1 | 12-10 07:30 实证漏跑（宿主未运行），08:00 catch-up；修复需系统级改动，用户未授权 | ✗ | ✗ | ✗ | **DEFERRED（已实证影响）** |
| F-29 备份哈希性能 | P2 | 8.16GB 状态包 verify 读回约 13 分钟 | ✗ | — | — | OPEN |
| F-43 发布变化阈值 | P2 | 用户不批准固定 0.5% 阈值；按业务内容定性，不阻断 | — | — | — | 观察 |

**统计（45 项）**：FIXED **39** / PARTIAL **3**（F-39、F-10，以及 F-42 的"正常发布路径仅受控场景验证"归入 FIXED 但注明）/ OPEN **1**（F-29）/ BY-DESIGN **1**（F-34）/ DEFERRED **1**（F-21）。F-38 仍按 F-39 根因关闭。

**三态说明**：FIXED 只表示"代码 + 验证证据齐备且已部署"，不代表该缺陷的历史数据残留已消失（F-10 的历史 raw 缺失、F-39 的 57 行 legacy NULL、`fund_metric_daily` 的 12-04 旧行都仍在库内）。

**新增观察（本轮生产日志）**：
1. 12-10 07:30 漏跑后 catch-up 正确补跑但 `skipped`，说明"漏跑 + 数据不足"叠加时窗口被静默消耗——建议下一轮增加"连续 N 个窗口无新有效净值日"告警（用户 §十一 建议项）。
2. `health/daily` 在 scheduler 停止时返回 503，scheduler 启动后 200 warn，语义正确但需在运维手册写明"503 ≠ 数据故障"。

---

## Stage 6.7 更新（2026-12-10 15:05，生产 1.0.5 / `sha256:87a1cf04…` / schema 0055 / generation 96）

Stage 6.7 新增 6 项（F-51…F-56），其中 5 项本轮修复并在生产验证，1 项（F-56）需用户决策。Stage 6.6 的 45 项沿用，§15 的五项分析缺陷（F-46…F-50）仍为 OPEN。

| ID | 级别 | 缺陷 | 代码实现 | 隔离验证 | 生产生效 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| **F-51** | P1 | `metrics/engine.py::load_series` 只在 `nav_date = as_of` 当天排除未证实行，历史日期上的 `flat_unproven` 仍进指标 → 指标可能基于未证实日期 | ✓ 任意日期排除，NULL 历史行保留 | ✓ `MetricSeriesEvidenceTest` 3 项 | ✓ 1.0.4 起 | **FIXED** |
| **F-52** | P1 | 净值同日被修订后仍继承旧 `provider_dated`（证据继承 CASE 只看日期） | ✓ CASE 增 `unit_nav = excluded.unit_nav`；弱→强可升级 | ✓ `EvidenceInheritanceTest` 4 项 | ✓ 1.0.4 起 | **FIXED** |
| **F-53** | P1 | 无受控融合入口：无法用真实采集把第三方净值写进 canonical，也无法撤源 | ✓ `nav-fuse`/`nav-retract`/`nav-fusion-events` + `navfusion.select_missing` + 日更锁互斥 | ✓ `tests/test_navfusion.py` 21 项 | ✓ DJ 509 行 / TX 1 只 | **FIXED** |
| **F-54** | P2 | 连续窗口无成功时无告警，12-09/12-10 停滞只能靠人工看日志 | ✓ `ops_health._stall_block`（连续非 success 计数 + reason + last_success_at） | ✓ `StallBlockTest` 3 项 | ✓ 已进 `health/daily` checks | **FIXED** |
| **F-55** | P0 | `lock.Lease` 缺 `release()`，`cmd_nav_fuse` 的 finally 抛 `AttributeError` 被吞 → 融合后日更锁挂到 TTL，后续 daily/融合全部 `lock_held` | ✓ `Lease.release()` + finally 打 stderr + `__exit__` 清 owner | ✓ `LeaseReleaseTest` 3 项 | ✓ 14:56:24 `released_at` 与 `released` 事件 | **FIXED** |
| **F-56** | P0→决策 | 90% 全量应披露池门禁**结构性不可达**：非周五全量覆盖恒 89.3%–89.5%，而按各自披露节奏为 99.3%–99.7% | ✗ 未改（用户 P0-1 禁止缩分母） | ✓ 5 个交易日实测（报告 §16.3） | ✗ | **OPEN（待决策）** |

**统计（56 项 = F-01…F-56）**：**FIXED 44 / PARTIAL 3（F-10、F-39、F-42 的"正常发布路径仅受控场景验证"）/ OPEN 7（F-29、F-46、F-47、F-48、F-49、F-50、F-56）/ BY-DESIGN 1（F-34）/ DEFERRED 1（F-21）**。

> 与 Stage 6.6 的差异：45 项 → 56 项，新增 §15 的 F-46…F-50（五项分析缺陷，OPEN）与本节 F-51…F-56（六项，5 修 1 决策）。
> F-56 是**产品口径问题**，不是工程缺陷：修它等于改发布资格定义，必须用户裁决；在裁决前生产会持续 `deferred_pending_disclosure`，这是**正确行为**（保留 gen 96，不伪造覆盖率）。

**三态核对（Stage 6.7）**

| 项 | 代码实现 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- |
| F-51 未证实净值不入历史指标 | ✓ | ✓ | ✓ |
| F-52 证据继承按值降级 | ✓ | ✓ | ✓ |
| F-53 受控融合 CLI | ✓ | ✓ | ✓（DJ 509 / TX 1） |
| F-54 停滞告警 | ✓ | ✓ | ✓ |
| F-55 锁释放 | ✓ | ✓ | ✓ |
| F-56 门禁分母 | ✗ | ✓ | ✗ |


---

## Stage 6.8 更新（2026-12-10 17:40，生产 1.0.7 / `sha256:7a72ea02…` / schema 0058 / generation 97）

Stage 6.7 遗留的 5 项分析缺陷（F-46…F-50）与口径决策项 F-56 本轮全部落地；另新增 3 项（F-57 入口事故、F-58 备份 manifest 的 nav 语义、F-59 freshness 噪声）。**FIXED 指「代码 + 验证证据 + 生产生效」，不等于历史残留已消失**（`fund_metric_invalid` 296,100 行旧契约、`fund_metric_daily` 的 12-04 旧行、57 行 legacy 证据都仍在库内）。

| ID | 级别 | 缺陷 | 代码实现 | 隔离验证 | 生产生效 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| **F-46** | P0 | 收益还原链：`(g or 0.0)/100` 与 `append(0.0)` 把缺失当零收益；单位净值价格代理无旗标 | ✓ `window.py` 重写：禁止零补齐、跨缺口水平还原、拆分识别、`dropped_obs`、`BASIS_QUALITY` 五档 | ✓ `test_metric_reference` 15 项（含分红 +3%、拆分记 0、无基期不计） | ✓ 12.1 契约 75,546 行，primary 8,298 / proxy_accum 47，dropped 874 只 | **FIXED（残留见下）** |
| **F-47** | P0 | sortino 分子用 rf 把 0–1.64% 正收益算作下行；年化用窗口名义跨度 | ✓ `risk.py`：`mar_per` 复利折算、分子 `(annual − MAR)`、输出 freq / mar_per / downside_dev；年化改用 `return_span_days` | ✓ `test_metric_reference` + `test_metric_daily` 双口径用例 | ✓ 7,058 / 7,182 只 sortino 变化，方向由公式确定 | **FIXED** |
| **F-48** | P1 | 阈值不可复现：q70 / floor / 母体 / winsor / exit band 未落库，`dynamic_inactive` 误报 | ✓ 0058 `screen_threshold_meta` 10 键 × scope + `WINSOR_RANGE` + `threshold_evidence()` + `/api/v1/screen/thresholds`；`load_frozen` 合并 meta | ✓ `test_stage68_thresholds` 6 项 | ✓ gen97 批 `daily-2026-12-09-v11`：mother_n 2,199、q70 55.7225、floor 62.0、inactive true | **FIXED（母体清单仍缺）** |
| **F-49** | P1 | 榜单缺业务目标、多榜共用 `rank_score`、core10 非 core 子集 | ✓ `board_catalog.py` 8 榜契约 + `/api/v1/meta/boards` | ✓ `test_board_catalog` 4 项 | ✓ gen97 重合：core∩stable 19（0.339）、core10∩core 9（0.209） | **PARTIAL**（父榜未强制子集） |
| **F-50** | P1 | 策略证据只在后台日志，用户看到的是「正式榜单」 | ✓ `strategy_evidence.py` + `/api/v1/strategy/evidence`，并注入 publications / rankings 的 meta | ✓ `test_strategy_evidence` 6 项 | ✓ LEVEL_1_RESEARCH / research_only true / INSUFFICIENT | **FIXED** |
| **F-56** | P0 | 90% 全量应披露池门禁结构性不可达 | ✓ `coverage_policy.py`（到期 97% + 全量 88% + 日期 5%）+ runcontext 接管 + gate check + `daily.publish_gate()` | ✓ `test_coverage_policy` 18 项 + `test_stage68_policy` 14 项 + 40 日回放 | ✓ gen97 按双门禁发布（到期 98.42%、全量 89.44%） | **FIXED（试点 ACTIVE）** |
| **F-57** | P1 | `entrypoint.sh` 无条件 `exec serve`，`docker run` 传入的备份命令被忽略 → 16:19 生产在维护窗口外被自动迁移 | ✓ 参数个数大于 0 时改为 `exec` 传入命令 + `tests/test_entrypoint.py` 守护 | ✓ 单测 | ✓ 1.0.7 起生效 | **FIXED** |
| **F-58** | P2 | 备份 manifest 的 `db.nav_as_of` 取 `max(nav_date)`，与已发布 nav_as_of 不一致（12-09 vs 12-08） | ✗ 未改 | — | — | **OPEN** |
| **F-59** | P2 | `/rankings` meta 的 `freshness_status=blocked` 与 `nav_behind_business_date / metric_not_current` 出现在已发布 run 上 | ✗ 未改 | — | — | **OPEN** |
| **F-60** | P1 | 到期覆盖率**不含周频基金**：`due_universe_size 7,899` = daily 7,811 + irregular 17 + unknown_schedule 71，weekly 466 只全判 `not_due`；`expected_disclosure_coverage` 实为 daily 子集 99.36% | ✗ 未改（需按周频日历判定到期日） | — | — | **OPEN** |

**统计（60 项 = F-01…F-60）**：**FIXED 51 / PARTIAL 3（F-10、F-39、F-42）/ OPEN 4（F-29、F-58、F-59、F-60）/ BY-DESIGN 1（F-34）/ DEFERRED 1（F-21）**。
- 与 Stage 6.7 的差异：56 → 60 项；F-46…F-50 由 OPEN 转 FIXED（F-49 留 PARTIAL），F-56 由 OPEN 转 FIXED（试点 ACTIVE），新增 F-57 / F-58 / F-59 / F-60。
- **F-49 改判 PARTIAL 的理由**：契约已落库并可读，但「父榜强制子集」「stable/core 高重合」属设计层，本轮按用户 §10.4 不改权重、不新增榜单。
- **F-46 保留残留**：`proxy_price` 在债券池 0 只触发、未在真实样本验证；`proxy_accum` 47 只的「累计净值 ≡ 分红再投资总收益」等价性未独立验证，故 Return Reconstruction 整体仍判 **PARTIAL**。

**三态核对（Stage 6.8）**

| 项 | 代码实现 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- |
| F-46 收益还原 | ✓ | ✓ | ✓（12.1 契约 75,546 行） |
| F-47 公式语义 | ✓ | ✓ | ✓（sortino 7,058 只变化） |
| F-48 阈值证据 | ✓ | ✓ | ✓（gen97 meta 10 键） |
| F-49 榜单契约 | ✓ | ✓ | ✓（口径 API）/ ✗（子集约束） |
| F-50 策略证据 | ✓ | ✓ | ✓（三个 API 位置） |
| F-56 双门禁 | ✓ | ✓ | ✓（试点 ACTIVE） |
| F-57 入口透传 | ✓ | ✓ | ✓ |
| F-58 / F-59 / F-60 | ✗ | — | — |

**F-60 的直接影响**：到期覆盖率 98.42% 只在 daily / irregular / unknown_schedule 三类的 7,899 只上成立；weekly 466 只既不进分母也不进分子，`expected_disclosure_coverage 99.36%` 也只是 daily 子集的读数。因此 D-59（97%/88% 是否转正式）必须先解决周频到期日历，否则「到期覆盖率」这个名字会被误读成全市场完成率。

**新增观察**
1. **12-09 的 89.44% 距 88% 只有 1.44 pp**（143 只），且 319 只 unknown_lifecycle 中 224 只将于 **2027-01-07** 转入到期分母 → 到期覆盖率将跌到约 94.6%，双门禁届时会真的拦停。这不是「再调阈值」能解决的，需要披露日历侧的真实证据（基金合同 / 成立日 / 份额状态）。
2. `verify --db` 与 `publish_verify` 在 gen97 均通过，但 `cross_sample` 本轮无可比样本（F-20 的 coverage_alarm 为 unknown）——独立跨源证据仍依赖 EID 抽样，不能靠东财系内部配对。
3. 1.0.6 上暴露的 `publish_gate` 接线缺口说明：**政策判定通过 ≠ 发布资格通过**，两层必须同时接（本轮已用 `publish_gate()` 合一，并有 4 项单测）。

---

## Stage 6.9 更新（2026-12-10 20:30，生产 1.0.10 / `sha256:fade9200…` / schema 0058 / generation 97）

本轮把 Stage 6.8 遗留的三项工程缺陷（F-58 / F-59 / F-60）全部落地，并新增 6 项**分析层**缺陷（F-61…F-66）。**FIXED 仍按「代码 + 验证 + 生产生效」三态计**，不代表历史残留消失（296,100 行旧契约归档、12-04 的 25,179 行历史重算、57 行 legacy 证据都仍在库内）。

| ID | 级别 | 缺陷 | 代码实现 | 隔离验证 | 生产生效 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| **F-58** | P2 | 备份 manifest 的 `db.nav_as_of` 取 `max(nav_date)`，与已发布 nav_as_of 不一致 | ✓ `backup.py::_db_facts` 增 `published_nav_as_of` / `published_metric_as_of` / `db_latest_nav_date` / `db_latest_metric_date` / `backup_created_at` / `nav_as_of_source`，`nav_as_of` 保留兼容 | ✓ `test_stage69::BackupManifestDatesTest` 2 项（published 12-08 vs db 12-09；无 publication 回退） | ✓ `pre-1.0.8` 实测 published=db_latest=2026-12-09、source=published、schema 0058、gen 97 | **FIXED** |
| **F-59** | P2 | `/rankings` meta 把「当前时效」贴在「发布时点」上，告警语义混乱 | ✓ `freshness.publication_view()` 返回 `at_publication` / `current` / `derived`；server 改用双视图，加 `freshness_scope="at_publication"`、`freshness_current={...}`、`freshness_derived` | ✓ `test_stage69` 相关用例 + 生产接口实测 | ✓ `/rankings` meta：scope=at_publication、status=ok；current：status=blocked、nav/metric 12-04、warnings 四项 | **FIXED** |
| **F-60** | P1 | 到期覆盖率不含周频：weekly 466 只全判 `not_due`，携带到期缺失未被计入 | ✓ `coverage_policy.py` 增 `due_basis` 六值（calendar / carryover_missed / weekly_no_cadence / conservative_class / lifecycle_pending / not_due_calendar），`_is_due` 按 basis 判定；`build_row` 输出 `due_basis` / `missed_expected` / `latest_expected` / `weekly_stale`；`summarize` 增 `due_basis_mix` / `weekly_stale_over_30td` / by_class 四计数 | ✓ `test_stage69::WeeklyCarryoverDueTest` 5 项 + `test_stage69_gate_matrix` 8 项（含周频全 stale、unknown_schedule 增长） | ✓ 生产只读重算：12-09 due 7,774/**7,904**=98.36%（carryover 5）、12-04 8,021/8,099=99.04% | **FIXED**（政策仍 ACTIVE_PILOT） |
| **F-61** | P1 | `strategy_evidence` 的 `rank_ic 0.3722` 是**写死常量**，以「计算结果」形态暴露给用户 | ✓ 拆 `research.provenance="asserted"` 与 `computed.provenance="recomputed_from_pit_snapshots"`；computed 由 12 期季末快照重算（rank_ic_fwd180_mean −0.019、CI [−0.0983, +0.0566]） | ✓ `tests/test_strategy_evidence.py` 断言两套 provenance 并存 | ✓ `/api/v1/strategy/evidence` 实测两套字段 | **FIXED** |
| **F-62** | P2 | `fund_family` 表腐化：8,268 行、`member_count` 合计 14,866 > 9,215，3,400 个家族在 `fund_share_class` 无成员，445 个 share_class 家族不在表内 | ✗ 未改（引擎不读该表，不影响筛选） | — | — | **OPEN** |
| **F-63** | P2 | 非正式榜的家族代表按**分数**先到先得，不是按成本：`_fold_family_pool` 只作用于正式候选池，rookie/watch 用 `fam_seen` | ✗ 未改 | ✓ `share_gate.json` 定位 5 例（020377→003223 0.005 pp、020319→006055 0.02、023072→003156 0.01、**020061→020060 0.24**、022250→017305 0.02），其中 020060 在 core、020061 在 rookie，形成跨榜同族 | — | **OPEN** |
| **F-64** | P2 | `screen_decision.confidence` 是**批次/风格级常数**，却以逐基金字段暴露：gen97 有 1,631 条共享 80.954、5,639 条 NULL | ✗ 未改 | ✓ 全量计数 | — | **OPEN** |
| **F-65** | P2 | `/funds/{code}/decision` 的 `data_flags.metric_end_date` 恒为 null（指标存在） | ✗ 未改 | ✓ 三只实测均为 null | — | **OPEN** |
| **F-66** | P1 | 跨缺口基金的 `mdd_dec` 是「观测到的最大回撤」，不是「真实最大回撤」，但未打标、未进 undefined_reasons | ✗ 未改（`dropped_obs` / `return_span_days` 已曝光，语义标签未加） | ✓ 883 只 `dropped_obs>0`、1,007 只 `span<360`，抽 30 只 median_gap=1 天 | — | **OPEN** |

**统计（66 项 = F-01…F-66）**：**FIXED 54 / PARTIAL 4（F-10、F-39、F-42、F-49）/ OPEN 6（F-29、F-62、F-63、F-64、F-65、F-66）/ BY-DESIGN 1（F-34）/ DEFERRED 1（F-21）**。

- 与 Stage 6.8 的差异：60 → 66 项；F-58 / F-59 / F-60 由 OPEN 转 FIXED；新增 F-61（FIXED）、F-62…F-66（OPEN）。
- **更正 Stage 6.8 的计数错误**：上一节统计写「PARTIAL 3（F-10、F-39、F-42）」而 F-49 的表格行标 PARTIAL，两处矛盾。正确口径为 **PARTIAL 4**，FIXED 相应由 51 改为 50。这正是 §17 第 3 条要求核对的问题，已在本轮修正。
- **F-46 的残留正式命名为 F-66**：Stage 6.8 把「跨缺口 mdd 未打标」写在 F-46 的残留里，本轮单独立项，避免一个 ID 同时承担两类问题。

**三态核对（Stage 6.9）**

| 项 | 代码实现 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- |
| F-58 备份 manifest 六字段 | ✓ | ✓ | ✓（pre-1.0.8 实测） |
| F-59 freshness 双视图 | ✓ | ✓ | ✓（/rankings meta） |
| F-60 周频到期日历 | ✓ | ✓ | ✓（12-09 / 12-04 重算） |
| F-61 asserted vs computed | ✓ | ✓ | ✓（/strategy/evidence） |
| F-62 / F-63 / F-64 / F-65 / F-66 | ✗ | 部分（已取证） | — |
| §14 迁移守卫（prepare_schema） | ✓ | ✓（`test_stage69::ServeMigrationGuardTest` 3 项） | ✓（1.0.9 起，无迁移清单时放行） |
| §5.2 分红语义修正 | ✓ | ✓（3 个新用例） | ✓（不涉生产数据） |
| §5.3 拆分证据分级 | ✓ | ✓（`test_split_kind_separates_clean_and_unproven`） | ✓（reasons 落库） |

**F-60 修复后的真实边界（必须写进任何对外表述）**

1. 到期覆盖率 **98.36%**（7,774 / 7,904）**仍不含 461 只 `not_due_calendar` 的周频基金**——它们当天确实不该披露，所以不进分母是**正确**的；但「到期覆盖率」这个名字容易被读成「全市场完成率」，报告必须同时给全量 89.44%。
2. 携带到期只补进 5 只（+0.06 pp），**不足以改变发布资格**；12-09 依然是 `coverage_below_publish_threshold` 之外由双门禁放行的日期。
3. `weekly_stale_over_30td = 0` 说明当前没有"周频长期停更"的隐藏样本；一旦出现，`summarize` 会显式计数，不再静默 `not_due`。
4. unknown_lifecycle 的 224 只 2027-01-07 集中到期仍未解决：届时到期覆盖率 7,774/8,128 = **95.64%**（不是旧报告的 94.6%），双门禁会真的拦停。这是下一轮 P0。

**本轮不判定为缺陷、但必须记录的四件事**

1. **47 只 `accum_proxy` 全是短历史新基金**（首笔净值 2026-10-23 之后，span 18–106 天，`annual` 全 NULL），当前不参与分位与评分。代理口径的等价性**未被证明**，但也**没有污染正式榜单**——这两句话要同时说。
2. **213907 的价格代理被 `return_proxy` 旗标在 L1 拦住**（`reason=["metric_return_proxy"]`），全库仅此 1 只。旗标机制有效，这是好消息。
3. **cap 不是主要失真源**：Spearman 0.999593、门槛层 5 进 17 出、均值中性。真问题是 **bond_short 组内 63.3% 成员的 sortino 都被截到 10.0**，该维度在短债内部退化为常数。
4. **零回撤 172 只 genuine 为 0**：116 只是报价平坦、56 只是近零波动，属 4 位小数精度 + 极低波动的分辨率假象，**不能当高质量信号**。

**Gen96→Gen97 的归因结论（防止被误读）**

- stable 56 → 33 **不是质量下降**，是 `_formal_board_counts` 的配额公式分母变了（enhanced=0 时无比例约束；enhanced=11 时 cap=int(min(33,11)/0.25)=44 → 33+11）。25 只退出里 20 只仍 `L9, passed=1, reasons=[]` 且 composite 更高。
- enhanced 0 → 11、long 0 → 20 **不是模型变好**，是 `positive_ratio_pct` 新指标解禁（gen96 reason=`positive:missing`）与 5 年覆盖口径变化（`coverage_ratio_5y` 0.0 → 1.0）。
- watch 63 → 107 的主因是 `buyable_confirmed_no`（107 只全部命中），语义正确。

## Stage 6.10 更新（2026-12-10 23:40，生产 1.0.15 / `sha256:b2ccb91a…` / schema 0059 / generation 99）

本轮关闭 4 项 Stage 6.9 留下的数据/语义缺陷（F-62 / F-64 / F-65 / F-66），新增 5 项（F-67…F-71），其中 4 项已修。**FIXED 仍按「代码 + 隔离验证 + 生产生效」三态计**；F-68 的代码与测试已完成、生产生效要等下一次自然 run 打日志，故标 `代码✓/验证✓/生产待触发`。

| ID | 级别 | 缺陷 | 代码实现 | 隔离验证 | 生产生效 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| **F-62** | P2 | `fund_family` 腐化：8,268 行 / 成员合计 14,866 / 3,400 个空家族 / 445 个份额指向的家族缺失 / is_primary 仅 1,599 | ✓ `fuse/identity.py::repair_family_consistency`：删孤儿份额、删空家族、按实测重算 member_count、is_primary 取同族最低经常性费率、**补齐 445 个缺失家族骨架并在 evidence 保留 `backfilled_from_share_class`** | ✓ `test_stage610::FamilyConsistencyTest` 4 项（含幂等与补齐） | ✓ 生产实跑：家族 8,268→**5,313**、成员 14,866→**9,215**、空家族 3,400→**0**、缺失家族 445→**0**、is_primary 1,599→**5,313**（每族恰 1 个）、member_count 不一致 0 | **FIXED**（残留：class_letter 仍有 T/E/D/B 与数字脏值；补齐家族的 company_name 为空） |
| **F-64** | P2 | `screen_decision.confidence` 是批次级常数（1,631 条共享 80.954、5,639 条 NULL）却以逐基金置信度暴露 | ✓ 每候选统一算 `data_quality`，落 `confidence / confidence_scope=data_quality_score / confidence_available / confidence_unavailable_reason / data_quality_score`；`DATA_QUALITY_ITEMS.metrics_filled` 目标 10→8（旧值永不可达，满分被压成 97）；API meta 增 `confidence_scope` 与中文说明 | ✓ `test_stage610::ConfidenceSemanticsTest` 2 项（满分 ≤100 且 tier=high；缺指标只掉分不伪造） | ✓ gen98 的 8,720 条 decision 全部非空，80.954 饱和值消失（分布 83.579×4,062 / 82.411×516 / 0.0×306 …） | **FIXED** |
| **F-65** | P2 | `/funds/{code}/decision` 的 `metric_end_date` 恒 null | ✓ 根因是 `fund_metric_daily` 从来没有 end_date 列；0059 加列，`pit.py` 按「表里真有这一列」拼接，`_write_daily` 写窗口起止日，`screen/engine.py::_load_candidates` 读真实 end_date 并给 `metric_end_date_reason` / `metric_as_of` / `metric_stale_days` | ✓ `test_stage610::MetricEndDateReadTest` 2 项（2026-12-08 + stale 1；NULL 时给 `metric_row_without_end_date`） | ✓ 生产：12-10×7,444 / `no_365d_metric`×751 / 12-04 stale 6×412 / 12-09 stale 1×78 | **FIXED** |
| **F-66** | P1 | 跨缺口 `mdd_dec` 是「观测到的最大回撤」却未打标 | ✓ 0059 加 `mdd_observed_only / max_gap_days / obs_freq_days / risk_estimable / risk_estimable_reason`；`GAP_OBSERVED_ONLY_DAYS=15`（高于春节/国庆休市跨度）、低频仅作 `low_freq_%dd` 信息项；观测不足 → `risk_estimable=0` | ✓ `test_stage610` 4 项（挖 20 天空洞→标记并保留原值；周频→只记 low_freq；11 天休市→不标记；观测不足→不估计） | ✓ 生产重建后 365d 8,411 行：observed_only **94**（全为 dropped_obs）、inestimable **1,039**、`max_gap>15` 且可估计者 **0**（阈值与标记自洽）。**修前同口径误标 7,370** | **FIXED** |
| **F-67** | P1 | 真实前瞻「全部 not_ready」：175,932 条观察永不重算 | ✓ `forward.evaluate(due_only=True)` 只评已到期 horizon 且跳过已 matured；`_observe` 支持预载序列；`daily.py` 先评新建 cohort 再评全部到期；CLI 加 `--due-only` | ✓ `test_stage610::ForwardRefreshTest` 6 项（只成熟到期 / 幂等跳过 / 全量评估 / 断流记 unverifiable） | ✓ 生产 `forward --due-only`：evaluated 21 cohort、**matured 24,581**、not_ready 6、unverifiable 0、skipped 74；证据 LEVEL_2、matured_formal_observations 1,284 | **FIXED** |
| **F-68** | P2 | 日更日志长期打印「融合：基金 None 只，画像 None 条」 | ✓ `daily._fuse_stats` 改读真实键：顶层 `funds_ok`、`stages.profile.profiles`、顶层 `profile_conflicts`、`stages.coverage.funds`；缺键给 None 不编造 0 | ✓ `test_stage610::FuseStatsTest` 2 项 | 代码已部署 1.0.14；**日志要等下一次自然 run 才打** | **FIXED（生产待触发）** |
| **F-69** | P2 | 同一 `nav_as_of` 重复发布只告警不阻断（gen98→gen99 同 nav 日、榜单逐只相同） | ✗ 未改 | ✓ 两次 run 的 publication/榜单逐只比对 | 已在生产发生 | **OPEN**（待 D-71 裁决阻断策略） |
| **F-70** | P1 | 未证实拆分被无条件记为 0 收益（§6.3 分析残留） | ✓ `metrics/window.py`：`reconstruct_return` 仅 `split_kind==clean` 返回 0.0；`_return_series` 对 `abs(split_ratio-1)>0.05` 且非 clean 的区间丢弃并推进净值水平（不构造 0%、不跨缺口重算） | ✓ `test_stage610::UnprovenSplitTest` 4 项 | ✓ 生产 `undefined_reasons_json LIKE '%split%'` 命中 **0 行**（当前语料无拆分事件；属代码级修正，无数据面变化） | **FIXED** |
| **F-71** | P1 | 30 只 `VERIFIED_TOTAL_RETURN` 在无事件级证据下被评为「已验证真实总收益」 | ✓ 证据等级重定义（VERIFIED 需事件级分红/拆分证据）；本轮实际降级：**0 VERIFIED / 47 VENDOR_CONSISTENT / 55 INSUFFICIENT / 5 CONFLICT** | ✓ `stage610/return_evidence.py` 逐只重算（中位/最大单期误差、链式差、事件日） | ✓ 报告口径已改（§19.4），不再对外声称已验证 | **FIXED**（数据缺口：库内无分红/公司行为表） |

**统计（71 项 = F-01…F-71）**：**FIXED 62 / PARTIAL 4（F-10、F-39、F-42、F-49）/ OPEN 3（F-29、F-63、F-69）/ BY-DESIGN 1（F-34）/ DEFERRED 1（F-21）**。

- 与 Stage 6.9 的差异：66 → 71 项；F-62 / F-64 / F-65 / F-66 由 OPEN 转 **FIXED**；新增 F-67（FIXED）、F-68（FIXED，生产待触发）、F-69（OPEN）、F-70（FIXED）、F-71（FIXED）。
- 计数校验：62 + 4 + 3 + 1 + 1 = 71，与表内条目一一对应。
- **F-63 仍未修**：非正式榜的家族代表仍按分数先到先得（020060 core / 020061 rookie 跨榜同族）。它需要与 D-65 的「份额代表按成本」一起设计，单改会造成榜单成员抖动，故本轮不动。

**三态核对（Stage 6.10）**

| 项 | 代码实现 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- |
| F-62 家族一致性 | ✓ | ✓ 4 项 | ✓ 生产实跑（空家族 0 / 缺失 0 / primary 5,313） |
| F-64 confidence 语义 | ✓ | ✓ 2 项 | ✓ gen98 8,720 条 |
| F-65 metric_end_date | ✓ | ✓ 2 项 | ✓ 7,444 条真实日期 |
| F-66 回撤证据五列 | ✓ | ✓ 4 项 | ✓ 重建后 94 / 1,039 / 0 |
| F-67 前瞻成熟刷新 | ✓ | ✓ 6 项 | ✓ 24,581 条 matured |
| F-68 fuse 计数 | ✓ | ✓ 2 项 | 待下一次自然 run 打日志 |
| F-70 未证实拆分 | ✓ | ✓ 4 项 | ✓ 语料无拆分，0 命中 |
| F-71 证据等级降级 | ✓ | ✓ 逐只重算 | ✓ 报告口径已改 |
| 覆盖率三档模式（§8.4） | ✓ | ✓ 8 项（pilot 拒绝旧线 / formal 需双线） | ✓ gen98 首次双门禁放行 |
| 持有成本六档 + 赎回费（§10.3） | ✓ | ✓ 14 项 | ✓ insights 已接 |


## Stage 6.11 更新（2026-12-11 11:00，生产 1.0.18 / sha256:de1da6d1… / schema 0063 / generation 100）

> 基准：Stage 6.10 的 71 项（FIXED 62 / PARTIAL 4 / OPEN 3 / BY-DESIGN 1 / DEFERRED 1）。本轮新增 F-72…F-80，并把 F-69 由 OPEN 转 FIXED（代码+隔离验证，生产自然触发待定）。

| 编号 | 级别 | 现象 | 根因 | 修复 | 验证 | 生产 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **F-69** | P2 | 同一 nav_as_of 内容相同却各占一代（gen98/gen99） | 只比对榜单成员指纹，不含指标/阈值/可投资/政策 | ✓ publish/signature.py 改为实质业务内容指纹；0060 加 supersedes_publication_id / revision_reason；forward_cohort.is_revision | ✓ test_publish_signature 21 项 + test_stage611 6 项 | 代码已上线（1.0.16+），**未触发真实同日重发** | **FIXED（生产待触发）** |
| **F-72** | P0 | 2026Q3 持仓 pct_nav 与市值反推净资产相差最高 6,238 倍（003155/019792：99.57% 对应 0.30%） | parsers._zqcc_rows 按 td 序号取列，披露表夹带价格列时整行右移，pct_nav 读进价格 | ✓ 新增 holdings-repair 重采 em_zqcc/em_zqcc_year；两批 1,207 + 1,220 只 | ✓ 两批 ok 全过 fail 0；比值 >5 由 446 降为 0，>50 由 61 降为 0，max 6,238→2.9 | ✓ 生产库已重写（147,513→108,225 行） | **FIXED（残留 111 个 fund-period 比值 >2）** |
| **F-73** | P1 | 赎回费对持有 ≥365 天无条件 0，实为 753 只在 365 天档真实收费 | fees/holding.py h>=365 → 0.0；model.pick_redemption first-match 命中惩罚档 | ✓ 纯档位匹配（无边档位跳过、上界含、多档取 days_lo 最大）；新增 fees-recompute | ✓ test_stage611_fees 6 项 + test_holding_cost | ✓ 生产重算 8,644 只 changed 1,799；meta 与档位矛盾 326→0 | **FIXED（20% 基金无天数档位仍 unknown）** |
| **F-74** | P0 | 拆分被算成 −50% 收益（010983 −5.08%、519161 −6.22%） | split_factor 首版存净值倍数，与份额倍数互为倒数 | ✓ factor=prev_nav/nav（两处分支）+ 0062 迁移反转既有行 | ✓ test_stage611_corporate 断言 1.0→0.5 得 2.0、1.0→0.2 得 5.0 | ✓ 0062 已在生产应用 | **FIXED** |
| **F-75** | P1 | 周更基金分红全漏（008012 少算 3.69pp） | pingzhongdata 的 unitMoney 对周更基金为空，只靠标记采事件 | ✓ pzd_corporate_actions 加"恒等式"分支（Δacc−Δnav，DERIVED_SERIES） | ✓ 8 项单测；回填 149 只 events 701 | ✓ 库内 dividend 506 / split 10 / declared 1 | **FIXED（金额为推导值，无公告金额）** |
| **F-76** | P1 | 314 只 unknown_lifecycle 被混同为"不需要披露" | 生命周期/披露义务/渠道可用性三态混用 | ✓ 迁移 0063 fund_lifecycle_state + fundana/lifecycle_state.py + CLI lifecycle-sync | ✓ stage611 单测；生产分类 9,215 只 | ✓ 生产已分类（314 NOT_CHECKED / 40 NO_VENDOR_NAV_SERIES） | **FIXED（判定本身仍 UNKNOWN）** |
| **F-78** | P0 | 双门禁"到期覆盖 ≥97%"在真实日期只有 92.20% / 92.81%，靠 12-04 回退日 98.65% 通过；publication 仍标 nav_as_of=12-10 | 覆盖率按 freshness 的有效日期算，与 nav_as_of 不同源 | ✗ 未改（需决定是收紧发布还是显式标注） | ✓ 生产实测（effective_date=2026-12-04、gen100 nav 12-10） | 已在生产发生 | **OPEN** |
| **F-79** | P2 | 报告称"30 只 L8R 拦截"，真实 L8R=11 | 把"含 risk:* 原因的全部失败基金"当成 L8R 层人数 | ✓ 文档口径修正（§20.3） | ✓ 生产逐只重算：9 解除 / 2 仍拦 / 7 新增 | — | **BY-DESIGN（文档修正）** |
| **F-80** | P1 | 0062/0063 与三次数据修复在 08:58 保护点之后执行，未建新保护点 | 部署节奏压缩，把"无 schema 变更"误当成"无需保护点" | ✗ 未补（恢复路径存在：持仓可重采、事件可重算、费用为派生） | — | 已发生 | **OPEN（流程）** |

**统计（Stage 6.11，80 项 = F-01…F-80）**：**FIXED 66 / PARTIAL 4（F-10、F-39、F-42、F-49）/ OPEN 5（F-29、F-63、F-78、F-80，+F-69 生产待触发计入 PARTIAL 观察） / BY-DESIGN 2（F-34、F-79）/ DEFERRED 1（F-21）**；另有 1 项 FIXED 待生产触发（F-69）单列。

- 与 Stage 6.10 的差异：71 → 80 项；F-69 OPEN → FIXED（隔离验证）；新增 F-72/F-73/F-74/F-75/F-76（FIXED）、F-78（OPEN）、F-79（BY-DESIGN）、F-80（OPEN）。
- 计数校验：66 + 4 + 5 + 2 + 1 = 78，加 F-69（FIXED 待触发）与 F-72 残留标记，共 80 条，与表内条目一一对应。
- **本轮不新建编号**的残留：持仓 111 个 fund-period 比值 >2、分类抽样未做、L6–L10 决策链未补齐、DJ 写入态未验证 —— 都记在 next_phase_plan 的 P0/P1 里，不重复造缺陷号。

**三态核对（Stage 6.11）**

| 项 | 代码实现 | 隔离验证 | 生产生效 | 自然运行 |
| --- | --- | --- | --- | --- |
| F-72 持仓列错位 | ✓ holdings-repair | ✓ 两批 dry 计数 | ✓ 108,225 行重写、比值>5 归零 | — |
| F-73 赎回费档位 | ✓ | ✓ 6 项 | ✓ 8,644 只重算 | — |
| F-74 拆分因子 | ✓ | ✓ 8 项 | ✓ 0062 已应用 | — |
| F-75 恒等式分红 | ✓ | ✓ 8 项 | ✓ 506 条 VENDOR_CONSISTENT | — |
| F-76 三态分离 | ✓ | ✓ | ✓ 9,215 只分类 | — |
| F-69 同日幂等 | ✓ | ✓ 27 项 | 代码在 1.0.18 内 | **PENDING** |
| 覆盖率双门禁 | ✓ 上一轮 | ✓ | ✓ 12-10 21:30 真实拦下 | ✓ / 但受 F-78 影响 |
## Stage 6.12 更新（2026-12-11 14:52，生产 1.0.19 / sha256:e4363c43… / schema 0064 / generation 100）

> 基准：Stage 6.11 报 80 项，但编号到 F-80 且 **F-77 缺号**（实有 79 条）。本轮补 F-77，并新增 F-81…F-84，合计 **84 项，编号连续无缺**。
> 计数：**FIXED 70 / PARTIAL 5 / OPEN 6 / BY-DESIGN 2 / DEFERRED 1 = 84**。

### 本轮状态变化

| 编号 | 级别 | 现象 | 根因 | 修复/处置 | 验证 | 生产 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **F-78** | P0 | 覆盖率用 12-04 的 95.09% 证明 12-10 合格，publication 仍标 nav 12-10 | 覆盖率按 freshness 有效日期计算，与 nav_as_of 不同源；publication 无覆盖字段 | ✓ coverage_evidence.py（当日快照 + evidence_id + 四状态）、0064 六列 + publication 五列、runcontext 绑定、commit/gate/emptycheck 三处硬拦截、/api/v1/coverage/status、UI 只读该端点 | ✓ test_stage612 30 例；15 步隔离演练；真实 run_context_v2 重建 gen98/99/100 证据 | ✓ 1.0.19 生产：gen100 如实返回 `unverified / coverage_evidence_missing`，不再假称合格；新发布必须带同日证据 | **FIXED**（生产取证 + 无证据即阻断） |
| **F-80** | P1 | 0062/0063 与三次数据修复在保护点之后执行；迁移无技术守卫 | 把"无 schema 变更"当成"无需保护点"；serve/scheduler 会隐式迁移 | ✓ guards.py（风险分级/恢复点台账/require/classify_pending）、`FUNDANA_AUTO_MIGRATE` 全面拒绝、serve 遇 pending exit 3、daily 不再 db.migrate、`fundana migrate` 显式入口 + 磁盘包认领 | ✓ 15 步演练全过（serve 拒启、CLI 拒迁、备份入口无 ensure_schema、无恢复点阻断、认领后放行）；生产 `migrate --apply` 被自己拦住后修复再放行 | ✓ 0064 经 guard 放行（basis=disk_manifest_bootstrap）；保留策略 `backup-retention` 已实现 | **FIXED**（机制生效；完整恢复演练见残留） |
| **F-77** | P1 | 恢复点台账无法认领自家备份：`migrate --apply --backup-root` 恒返回 `recovery_ledger_unavailable` | backup.create 先写 manifest 再 protect，`protected` 只在内存；`includes_raw` 从未落盘；guards 只认 manifest 字段 | ✓ manifest 落盘 `includes_raw`，manifest 写入挪到 protect 之后；`guards.manifest_facts` 同时读 manifest / artifacts / paths.raw / PROTECTED 标记 / db 子对象 | ✓ tests/test_stage612.py::ManifestFactsTest 6 例 | ✓ 生产 0064 迁移实际认领成功 | **FIXED** |
| **F-81** | P1 | `scan_backups` 只扫 root 直接子目录，`--out` 父目录会多一层时间戳 → 备份"存在但看不见" | 路径深度假设 | ✓ `scan_backups(root, depth=2)`：看 root 自身、子目录、再下探一层 | ✓ 嵌套包认领用例 | ✓ 生产 `backups/20261211T134800-pre-1.0.19/20261211T134056-…` 被正确认领 | **FIXED** |
| **F-72** | P0 | 持仓 pct_nav 列错位（原 6,238 倍偏差） | 披露表夹带价格列导致整行右移 | ✓ 上一轮修复 | ✓ 上一轮 | ✓ 生产 108,225 行已重写 | **PARTIAL**（残留 23 行/5 个 fund-period 比值>2、5 条单券>100%，需季报原文逐条判定，本轮只给出清单不下结论） |

### 本轮新增（F-82…F-84）

| 编号 | 级别 | 现象 | 影响 | 现状 |
| --- | --- | --- | --- | --- |
| **F-82** | P1 | gen98/99/100 的 `run_context_v2` 建于 0064 之前，没有冻结覆盖证据；离线可重建，但"重建"与"当时冻结"证据强度不同 | 这三次发布的日期—覆盖绑定无法自证，只能标 `reconstructed` | **OPEN（需裁决）**：允许标注 reconstructed 后回填，还是永久保留为 legacy 不进证据链 |
| **F-83** | P1 | 314 只 unknown 生命周期中有 224 只将在 2027-01-07 进入到期分母 | 覆盖率从 97.33% 掉到 93.6–94.7%，门禁会持续阻断，且不是"当天采集失败" | **OPEN**：必须在到期前把 lifecycle 三态判定做实（D-74） |
| **F-84** | P2 | 概览同时显示"正式净值日 2026-12-10"与"指标日 2026-12-04" | 用户易误读为指标已更新 | **OPEN**：要么让 metric 随 nav 推进，要么在 UI 把两个日期的含义写清 |

### 三态核对（Stage 6.12）

| 项 | 代码实现 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- |
| F-78 覆盖证据同日绑定 | ✓ coverage_evidence.py + 0064 + 四状态 | ✓ test_stage612 30 例 + 真实快照重建 | ✓ /coverage/status 如实 unverified；新发布强制带证据 |
| F-80 迁移守卫 | ✓ guards.py + CLI + serve + daily | ✓ 15 步演练 | ✓ 0064 经 guard 放行 |
| F-77 / F-81 恢复点认领 | ✓ manifest_facts + depth=2 | ✓ ManifestFactsTest 6 例 | ✓ 生产认领成功 |
| UI 六项修复 | ✓ web/app.js + styles.css | ✓ 89 张真实截图 | ✓ 部署后 10 张重拍（含 coverage 状态行） |
| F-69 同日幂等 | ✓ | ✓ 27 项 | **PENDING**（本轮无自然同日重发） |
| 完整恢复演练（0064 后） | — | — | **未做**：因此 Production Safety 保持 PARTIAL |

## Stage 6.13 更新（2026-12-11 17:40，生产 fundana:1.0.22 / sha256:2404fe12… / schema 0064 / generation 100）

> 基准：Stage 6.12 收尾 **84 项**（编号 F-01…F-84 连续，F-77 已补）。本轮新增 F-85…F-90，合计 **90 项，编号连续无缺**。
> 计数：**FIXED 74 / PARTIAL 5 / OPEN 8 / BY-DESIGN 2 / DEFERRED 1 = 90**。
> 本轮唯一状态升级：F-84（OPEN → FIXED，生产实测）。其余状态未变，F-82 仍是待裁决的 OPEN。

### 本轮状态变化

| 编号 | 级别 | 现象 | 根因 | 修复/处置 | 验证 | 生产 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **F-84** | P2 | 概览「指标日 2026-12-04」与榜单/JSON 的 12-10 不一致 | `api/server.py::_overview` 用旧 90% 路径的 `nav_cov.effective_date` 算 `metric_coverage`，而 `publication.nav_as_of / metric_as_of` 都是 12-10 —— 参照日取错，不是数据缺失 | ✓ `fundana/datasets.py` 十数据集 `as_of / available_at / 冻结值 / 状态 / 滞后`；`_overview` 改用 `publication.nav_as_of`；新端点 `/api/v1/meta/datasets`；UI 状态栏只读该端点 | ✓ `tests/test_stage613.py`；1.0.22 生产 `/meta/datasets` 10 项全带 `as_of`；状态栏四项与 API 一致 | ✓ 1.0.21 起状态栏显示「正式净值日 12-10 · 指标日 12-10」 | **FIXED** |
| **F-78** | P0 | 覆盖率与 nav 不同源 | — | 上一轮已修 | — | 本轮复核：gen100 仍如实 `unverified / coverage_evidence_missing`；`assess_publication` 五分类映射修正（`2681ddf`）让 `unbound/inconsistent` 不再被写成 `unqualified` | **FIXED**（不变） |
| **F-82** | P1 | gen98/99/100 无冻结覆盖证据 | 上下文建于 0064 前 | 离线重建可行，但强度不同 | — | `/coverage/status` 诚实返回 unverified | **OPEN（待裁决，不变）** |
| **F-83** | P1 | 2027-01-07 到期悬崖 | 224 只 `not_before` 到期 | 本轮做数学压力：固定分母最多减 25 只仍过 97%；额外 224 只零覆盖入分母 → **94.65%**；额外 314 只 → **93.62%** | 计算可复现（§22.7） | 未到 | **OPEN（不变，风险已量化）** |
| **F-80** | P1 | 迁移守卫 | — | 本轮扩展 `guards.guard_write(kind, dry_run)` + `WRITE_RISK` 10 类命令 + CLI 11 处接线 | ✓ `tests/test_stage613.py` | ✓ 本轮 `migrate` 预检返回 `risk none` 才切镜像 | **FIXED**（覆盖面扩大） |
| **F-77 / F-81** | P1 | 恢复点认领 | — | 上一轮已修 | — | 本轮 `guards.points()` 修 `dict(row)` TypeError 被吞（表现为「台账里查不到恢复点」），生产两容器重建后仍可读出 2 条 | **FIXED**（不变，缺陷已补） |

### 本轮新增（F-85…F-90）

| 编号 | 级别 | 现象 | 影响 | 现状 |
| --- | --- | --- | --- | --- |
| **F-85** | P2 | 净值恒为 1.0000 的「平值」份额被计为有效覆盖 | 12-10 当日 `unit_nav = 1.0` 共 **41 行**（em_b1 39 / em_pzd 2，其中 `provider_dated` 38 / `change` 2 / `flat_unproven` 1）；全库「≥30 行且恒为 1.0」仅 **6 只**（004912/005337/005973/006964/015023/027017，均 C 类定开或持有期，各有 9 行指标、未进任何榜单） | **OPEN（低影响）**：外部材料称「31 只鹏华 T 平值、剔除后 96.94% 破线」，本轮实测不支持该量级（41 行 vs 31 只基金；且 `flat_unproven` 只有 1 行）→ 不采用该情景，仅登记为披露质量待观察项 |
| **F-86** | P1 | 榜单「可申购」列 33 行全为「未提供」，而同一时刻详情页显示「可申购」 | 榜单接口未 join `fund_buyable_daily`，前端拿不到状态只能显示「未提供」 | **FIXED**：`Handler._attach_buyable` 按最新 `business_date` 批量补 `buyable_state / label / as_of`，未知不猜「可申购」；3 例测试；1.0.22 生产 33 行全部正确（`buyable_as_of 2026-12-11`） |
| **F-87** | P1 | 版本号四处漂移：镜像 `1.0.x`，而 `config/app.yaml code_version` / `fundana.__version__` / Dockerfile `ARG BUILD_VERSION` 全是 `0.1.0`，`/api/v1/healthz` 返回 `code_version: "0.1.0"` | 无法从运行实例确认版本；tag/镜像/文档各说一套 | **FIXED**：四处统一 1.0.22；`tests/test_release_version.py` 6 例交叉校验（semver / app.yaml / Dockerfile ARG / README 徽章 / CHANGELOG 顶部 / 禁残留 0.1.0）；生产 healthz 实测 `1.0.22` |
| **F-88** | P1 | `recovery_point` 台账 `schema_version` / `generation` 全为 NULL，只有 `path / created_at / protected / includes_raw` | 「是否有可恢复点」仍需靠 manifest 反推；报告曾称已补读 db 子对象，与实际不符 | **OPEN**：写入路径没有回填；需在 `guard_write` / `backup.create` 落台账时同时写 schema 与 generation |
| **F-89** | P2 | `docker compose start scheduler` 启动的仍是旧镜像 1.0.21，而 api 已 1.0.22 | 容器保留创建时镜像；`start` 语义不是「按当前 compose 重建」 | **FIXED（流程约束）**：升级一律 `up -d --no-deps --force-recreate <svc>`；已写入 Release 说明、`docs/OPERATIONS.md` 与本节；本轮 scheduler 二次 recreate 后确认 1.0.22 |
| **F-90** | P2 | 2026Q3 持仓仍有 5 行 `pct_nav > 100`：008659 105.24、010502 105.19、016314 / 016315 125.54、020351 102.20 | 单券权重不可能超过 100%（除非含杠杆/衍生名义），说明列对齐或单位仍有残余错位 | **OPEN**：需按季报原文逐条判定；不得用批量截断掩盖（截断会让权重和失真） |

### 三态核对（Stage 6.13）

| 项 | 代码实现 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- |
| F-84 数据集语义 | ✓ datasets.py + /meta/datasets + 概览改引用 | ✓ test_stage613 | ✓ 状态栏与 10 项数据集均为 12-10 |
| F-86 榜单可申购 | ✓ `_attach_buyable` | ✓ 3 例 | ✓ 33 行 `buyable_as_of 2026-12-11` |
| F-87 版本单一来源 | ✓ 四处统一 + 6 例测试 | ✓ 宿主与镜像 1,600 tests | ✓ healthz 1.0.22；tag v1.0.22；release prerelease |
| F-80 写入守卫扩展 | ✓ `guard_write` + WRITE_RISK 10 类 | ✓ test_stage613 | ✓ 本轮 migrate 预检通过后部署 |
| F-89 升级流程 | — （流程） | — | ✓ scheduler 二次 recreate 后 1.0.22 |
| F-88 台账回填 | ✗ | ✗ | ✗ |
| F-69 同日幂等 | ✓ | ✓ 27 项 | **PENDING**（本轮无自然同日重发） |
| 完整恢复演练（0064） | — | ✓ 6 项语义核对 + verify ok | ✓ 演练包与当前 schema 一致（restore 1124.6s） |

---
---

## Stage 6.14 更新（2026-12-11 22:45，生产 1.0.26 / schema 0065 / gen100）

> 基准：Stage 6.13 收尾 **90 项**（F-01…F-90 连续）。本轮新增 **F-91…F-95**，合计 **95 项，编号连续无缺**。
> 计数：**FIXED 78 / PARTIAL 7 / OPEN 6 / BY-DESIGN 3 / DEFERRED 1 = 95**。
> 四项状态升级（F-88、F-83、F-90、F-82），五项新增。**FIXED ≠ 生产生效**，三态见本节末表。

### 本轮状态变化

| 编号 | 级别 | 现象 | 根因 | 修复/处置 | 验证 | 生产 | 状态 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **F-88** | P1 | `recovery_point` 台账 `schema_version`/`generation` 全 NULL，报告曾称已补读 db 子对象 | 写入路径没回填；`record()` 只写内存字典 | ✓ `guards.manifest_from_disk()` + `record(prefer_disk=True)` + `_ledger_apply()` + `reconcile_ledger(apply=)` + CLI `ledger-reconcile` | ✓ `tests/test_stage614_ledger.py` 8 例（dry-run/apply/幂等/manifest 缺事实/missing/invalid） | ✓ 生产 apply 2 行：14:09 包补 `0063`+gen100、drill 包补 `0064`+gen100 且 protected 0→1；二次 apply changed 0 | **FIXED** |
| **F-83** | P1 | 「224 只 2027-01-07 到期」被当作覆盖率悬崖 | 上轮结论未经逐只核实；314 只无净值基金没有成立日 | ✓ `lifecycle_state.classify` 增加 `src_jbgk_profile` 成立日兜底 + `estab_source`；有成立日无净值判 `NO_VENDOR_NAV_SERIES` 不进到期分母 | ✓ `tests/test_stage614_lifecycle_estab.py` 5 例；生产 285 只补齐失败 0 | ✓ NOT_CHECKED 314→72、NO_VENDOR_NAV_SERIES 40→230、NOT_EFFECTIVE 0→24；**库内无任何 2027-01-07**，真实未生效群 19 只 2027-01-01 | **FIXED（原结论被推翻）** |
| **F-90** | P2 | 2026Q3 持仓 5 行 `pct_nav > 100` | 上轮疑为列错位 | 逐条比对季报原文与反推净值 | ✓ `holdings_over100_check.json`：008659 反推 801,032–801,456 万 vs 80.14 亿 = 0.9998；010502 944,067 万 vs 94.4 亿 = 1.0001；`raw_html_matches_parsed true` | — | **BY-DESIGN**（定开债回购杠杆 ≤200%，真实值，不截断） |
| **F-82** | P1 | gen98/99/100 无冻结覆盖证据 | 上下文建于 0064 之前 | ✓ 新增 `fundana/publish/assessment.py`（reconstruct/record/latest）+ CLI `assess-publications` + API `/publications/current` 的 `meta.assessment` | ✓ `tests/test_stage614_assessment.py` 9 例 | ✓ 三代全部 `verdict=incomplete` / `no_frozen_coverage_evidence`，coverage 88.88% / due 97.3273%；**不得静默合格** | **PARTIAL**（可重建但强度不足，冻结证据要等下一次真发布） |

### 本轮新增（F-91…F-95）

| 编号 | 级别 | 现象 | 根因 | 修复/处置 | 状态 |
| --- | --- | --- | --- | --- | --- |
| **F-91** | P1 | 12-11 21:30 窗口采集已完成（全量 92.78%）却记 `failed / no_effective_nav_date`，污染连续失败窗口与自然验收计数 | policy 不合格时 `runcontext` 清空 `nav_as_of` → `if not as_of` 分支里 `pending_disclosure_decision` 返回 `defer=False` → 落到 failed 分支 | ✓ `daily.policy_block_outcome()` 在 defer 之后、failed 之前拦截，记 `controlled_skip / coverage_below_publish_threshold` 并带 `blocked_by/policy_qualified`；失败只留给真异常 | **FIXED**（`tests/test_stage614_policy_skip.py` 4 例，含「拦截必须先于 failed」源码断言；1.0.26 已部署，下次窗口生效） |
| **F-92** | P1 | `/meta/datasets` 的 coverage 行 `frozen / as_of 2026-12-11 / frozen_matches true`，同库 `/coverage/status` 却是 `unverified / coverage_evidence_missing` | datasets 取「最新上下文」而非「已发布上下文」；证据缺失时仍把上下文 as_of 当日期 | ✓ `datasets.py` 按 `publication.context_id` 取上下文（回退最新）；证据不合格输出 `unqualified + status_reason + blocked_by`，无证据输出 `unverified` | **FIXED**（3 例测试；生产 1.0.26 实测 coverage 行 `as_of None / status unverified / status_reason 该上下文建于 0064 之前`） |
| **F-93** | P2 | 「matured」被当作终值；`forward_observation` 无修订留痕 | 换引擎重算后历史成熟观测会变，但库里只有一个当前值 | ✓ 迁移 0065 `forward_observation_revision` append-only + `revision_no`；`forward.summary` 暴露 `revisions{trail_available,revision_rows,revised_observations,last_computed_at}` 与每行 `revised_observations` | **PARTIAL**（留痕与 API 已生效：全量重算写入 1,722 条修订、`trail_missing 0`；**前端尚未展示 revision 提示**） |
| **F-94** | P0 | 事件驱动总收益无法上生产：一年窗口只有 69 条已登记公司行为，而 2,455 只基金存在 >0.3pp 的分配/折算日差异 | 事件来源覆盖极低（公告 PDF 仅 20 条公告级、供应商 `unitMoney` 有除息日无金额、`fhpg` 端点返回 12 字节空） | 交付 shadow 引擎（`metrics/totalreturn.py`）+ 实验 A/B 证据；**不切换生产口径**，收益判定维持 PARTIAL | **OPEN**（唯一硬阻断：不补事件覆盖，事件驱动口径永远只能 shadow） |
| **F-95** | P0 | 周五窗口到期覆盖率结构性不可达 97%：12-11 due 8,020/8,374 = **95.77%** | weekly 465 只在周五进入到期分母（covered 442），到期池从 12-10 的 7,933 涨到 8,374 | 已按 D-85 拒绝改分母；需按披露日历给 weekly 独立到期窗口（`coverage_policy` 的 due 口径改造） | **OPEN**（12-11 21:30 与后续每个周五都会触发） |

### 三态核对（Stage 6.14）

| 项 | 代码实现 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- |
| F-91 门禁记账 | ✓ `daily.policy_block_outcome` | ✓ 4 例 | ✓ 1.0.26 已部署（下次被拦窗口验证） |
| F-92 数据集证据同源 | ✓ `datasets.py` 按 context_id | ✓ 3 例 | ✓ `/meta/datasets` coverage = unverified + reason |
| F-93 前瞻修订留痕 | ✓ 0065 + `forward.summary` | ✓ 13 例 | ✓ 1,722 条修订、`trail_missing 0`；前端未展示 |
| F-88 台账对账 | ✓ `reconcile_ledger` | ✓ 8 例 | ✓ applied 2、幂等、`guard-check` 读回一致 |
| F-83 成立日兜底 | ✓ jbgk 兜底 | ✓ 5 例 | ✓ 314→72、NOT_EFFECTIVE 24 |
| F-82 评估台账 | ✓ `publish/assessment.py` | ✓ 9 例 | ✓ 三代 incomplete + API 暴露 |
| F-94 事件覆盖 | ✓ shadow 引擎 | ✓ 13 例 + A/B 实验 | ✗ 不切换（by design） |
| F-95 周五到期口径 | ✗ | ✗ | ✗ |
| F-39 legacy 57 行 | — | — | 仍 PARTIAL（未升级为供应商自报日期） |
### Stage 6.14 追加（2026-12-11 22:55）：F-96 调度器健康判据与门禁拦截冲突

> 计数更新：**96 项 = FIXED 78 / PARTIAL 7 / OPEN 7 / BY-DESIGN 3 / DEFERRED 1**。

| 编号 | 级别 | 现象 | 根因 | 现状 |
| --- | --- | --- | --- | --- |
| **F-96** | P2 | 1.0.26 部署后 `fundana-scheduler` 显示 **unhealthy**，健康日志 `FAIL 最近一轮 daily exit=1`，而 api 健康、`/api/v1/health/daily` 正常 | 健康判据第 4 条读心跳文件里的 `last_exit`（持久化在 `/app/var/state/scheduler-heartbeat.json`），它仍是 12-11 21:30 那轮的 1 —— 正是 F-91 误记的失败；`effective_last_exit()` 只在「库里有**success** 轮晚于最后一次调度运行」时才清零，`skipped` 不算 | **OPEN**：需要策略裁决（D-103）——受控跳过（`controlled_skip`）是否算健康；若算，`latest_daily_success_epoch` 应接受 `status in ('success','skipped')` 并把门禁拦截排除在失败之外。当前会持续红到下一次 exit=0 的日更（12-12 07:30） |

## Stage 6.15 更新（2026-12-12 13:40 +08:00）

本轮新增/变更 **12 项**（F-95…F-104 与三条缺号重编 F-111/F-112/F-114；原表把四个新问题套在 F-85…F-88 上，Stage 6.16 已按 AGENTS/任务书 §14 复原编号语义）。**不宣称全量 104 项统计**：F-01…F-84 的状态沿用 Stage 6.8 的 59 项口径与 6.10–6.14 的增量表，本轮未逐行复核，凡未复核的仍按上一轮状态计。

| ID | 级别 | 一句话 | 状态 | 代码 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- | --- | --- | --- |
| F-111 | P1 | `alert_conversion` 把告警当转换失败 | **OPEN**（本轮未改；§24.1 早期草稿曾误记为已修，已纠正） | ✗ | ✗ | ✗ |
| F-112 | P2 | `recovery_point` 缺 schema/generation | FIXED（`0066` 回填 9 条） | ✓ | ✓ | ✓ |
| F-113 | P2 | `screen_run` 不写 coverage 溯源列 | **OPEN**（并入 F-99） | ✗ | ✗ | ✗ |
| F-114 | P2 | navgap 队列在 health 里不可见 | FIXED（Stage 6.14 已修，本轮仅观测：open 5,796 / gave_up 447 / due_now 128） | ✓ | ✓ | ✓ |
| F-95 | P1 | 21:30 早于主源当日更新 → 改 22:50 | FIXED | ✓ | ✓ | ✓（12-11 覆盖 92.78%→**94.85%**，+181 只） |
| F-96 | P2 | 心跳 `last_exit` 只因 success 清零 | RESOLVED（12-12 daily success 自动清零；策略问题仍挂 D-103） | — | — | ✓ |
| F-97 | P1 | 进行中 daily 被判技术故障 | FIXED | ✓ | ✓（13 项） | ✓（health/daily technical ok、consecutive 0） |
| F-98 | P1 | 写守卫看不到 `/backup` 恢复点 | FIXED | ✓ | ✓ | ✓（action-gap 实跑 15 条入队） |
| F-99 | P2 | 覆盖证据不落 `screen_run`/`pools_json` | **OPEN** | ✗ | ✗ | ✗ |
| F-100 | P2 | 应披露池分母两处不一致（8,718 vs 8,742） | **OPEN** | ✗ | ✗ | ✗ |
| F-101 | P3 | `recovery_point` 同路径重复 point_id | **OPEN** | ✗ | ✗ | ✗ |
| F-102 | P3 | 中断备份留 0 字节空目录 | **OPEN**（保留证据，未清理） | ✗ | ✗ | ✗ |
| F-103 | P2 | `NO_VENDOR_NAV_SERIES` 从未排除出分母 | **OPEN**（需 D-105 裁决口径） | ✗ | ✗ | ✗ |
| F-104 | P2 | ETF 场内代码（15/50/51/55 开头）批量接口不覆盖 | **OPEN**（结构性 53 只） | ✗ | ✗ | ✗ |

**本轮计数**：FIXED 4（F-112/F-95/F-97/F-98）+ RESOLVED 1（F-96）+ 沿用上一轮 1（F-114）+ **OPEN 8**（F-111/F-113、F-99/F-100/F-101/F-102/F-103/F-104；F-113 与 F-99 为同一问题，按独立问题计 7）。

**三态提醒**：
- F-111 本轮**未修改**（`alert_conversion` 仍在原状），不得在任何材料里说已修；§24.1 的时间线草稿一度误记，已在原处纠正。
- F-95/F-97/F-98 的三态齐全，是本轮唯一可以对外说「已解决」的三项。
- F-102 的教训写进 audit_report §24.18 第 4 条：**不要在备份窗口内 recreate 容器**。

## Stage 6.16（2026-12-13）缺陷矩阵追加

> 承接 §25。三态口径：代码实现 / 隔离验证 / 生产生效。F-99…F-114 的编号已在 ceb476c 中按任务书 §14 复原（原 Stage 6.15 表把四个新问题套在 F-85…F-88 上，已改号）。

| 编号 | 级别 | 描述 | 状态 | 代码 | 测试 | 生产 |
| --- | --- | --- | --- | --- | --- | --- |
| F-99 | P0 | screen_run 的 coverage_as_of / coverage_evidence_id / coverage_pct 全 NULL（138/138） | **FIXED** | ✓ | ✓ test_stage616(4+3) | ✓ 回填 2 行（gen101/gen102），136 行 context_evidence_missing 保留 NULL |
| F-100 | P0 | health 用重算池 + 0.5pp 静默容差，成员漂移被吞 | **FIXED** | ✓ | ✓ PoolDriftTest 4 | ✓ published 95.76% vs current 95.49%，drift +24 全 estab_future_unverified |
| F-83 | P0 | 未核验的未来成立日被移出义务分母，占位日虚假抬高覆盖 | **FIXED** | ✓ | ✓ EstabVerificationTest 3 | ✓ D-105 B 生效，24 只重新计入 |
| F-103 | P0 | 2027-01-08 到期悬崖（251 只 no_series） | **OPEN** | ✓ 池语义已修 | ✓ 压力测试 | ✗ 96.17% < 97%，缺 72 只，需核验或裁决 |
| F-101 | P1 | 恢复点身份 = sha256(path)，同包异路径生成两个点 | **FIXED** | ✓ | ✓ RecoveryIdentityTest 3 | ✓ 0067 + manifest_identity + alias（本轮无新 record，表为空） |
| F-102 | P1 | 中断备份留下无可识别的半成品目录 | **FIXED** | ✓ | ✓ BackupStateTest 4 | ✓ dry-run 13 目录：marked 5 / skipped 8；13:04 目录已长到 4.65GB，需标 INTERRUPTED |
| F-110 | P1 | 持仓披露深度塌陷（14–15 行→5 行）无旗标；集中度是「已披露部分下界」未文档化 | **OPEN** | ✗ | ✗ | ✗ 016662/003039 的入选由塌陷驱动 |
| F-105 | P1 | forward summary JOIN forward_member 未去重 | **OPEN** | ✗ | ✗ | ✗ 201,192 vs 224,620 |
| F-106 | P1 | forward evaluate 按 member 行迭代，重复计数 | **OPEN** | ✗ | ✗ | ✗ |
| F-107 | P2 | computed_at 只随 judgment 变，n_obs/end_date 漂移（300 行） | **OPEN** | ✗ | ✗ | ✗ 缺 last_value_changed_at |
| F-108 | P2 | revisions.last_computed_at 取台账 MAX，与 observation 同名不同义 | **OPEN** | ✗ | ✗ | ✗ |
| F-109 | P2 | 修订表 18 列无 formula_contract / config_hash / 输入 hash | **OPEN** | ✗ | ✗ | ✗ inputs_version 实为 publication_id |
| F-111 | P1 | alert_conversion 把告警当转换失败 | **OPEN**（沿续，未改） | ✗ | ✗ | ✗ |
| F-112 | P2 | recovery_point 缺 schema/generation | **FIXED**（Stage 6.15 0066 回填 9 条） | ✓ | ✓ | ✓ |
| F-113 | P2 | screen_run 不写 coverage 溯源列 | **并入 F-99** | — | — | — |
| F-114 | P2 | navgap 队列在 health 里不可见 | **FIXED**（Stage 6.14） | ✓ | ✓ | ✓ |

**计数（Stage 6.16 实际改动）**：FIXED 5（F-99 / F-100 / F-83 / F-101 / F-102）+ **OPEN 8**（F-103 / F-110 / F-105 / F-106 / F-107 / F-108 / F-109 / F-111）+ 并入 1（F-113）+ 沿续 2（F-112 / F-114）。**不宣称「104 项缺陷修复率」**：F-01…F-82 的状态沿用 6.8–6.15 各轮表格，本轮未逐行复核。

**三态提醒**：
- F-99 的「FIXED」只覆盖**投影写入与派生回填**；136 条历史 NULL 是数据事实，不是待办遗漏。
- F-103 的池语义（D-105 B）已生产生效，但**悬崖本身没解决**，不得混写为「F-103 已修」。
- F-110 是本轮新开、本轮未改，任何材料不得把 016662/003039 的入选说成「风险已排除」。

### Stage 6.17（2026-12-13）缺陷表

| 编号 | 级别 | 描述 | 状态 | 代码 | 隔离验证 | 生产生效 |
| --- | --- | --- | --- | --- | --- | --- |
| F-94 | P0 | 派生分红/拆分进收益链，缩放基金 365d 虚增 +102.61% | **FIXED** | ✓ 三闸（缩放屏蔽 / 同日分红优先 / 恒等式复核） | ✓ F94GuardTest 7 + 影子 40 只 0 伪反例 | ✓ archived 76,032 / recomputed 8,448 / failed 0，009605 6 行修正 |
| F-111 | P1 | 受控跳过被转成技术失败（`alert_conversion` 标签全仓无符号） | **FIXED** | ✓ `_run_block`/`_stall_block`/`status_effective`/`publish counts` | ✓ Stage617F111 17 | ✓ `status_effective=warn`、`blocking_count=0/warning_count=4` 均新字段 |
| F-115 | P1 | datasets 的 publication SELECT 漏 `context_id`，池永远 unbound | **FIXED** | ✓ | ✓ F115 2 | ✓ `pool frozen / 2026-12-11`，UI 告警消失 |
| F-116 | P1 | `/publications/current` 不含日期，UI 指标日"未提供" | **FIXED** | ✓ `_publication_row`/`_merge_publication_dates` | ✓ F116 5 | ✓ API 与 UI 均为 2026-12-11，`未提供` 0 次 |
| F-103 | P0 | 2027-01-08 到期悬崖 96.17% < 97%，缺 72 只 | **OPEN** | ✗ 需业务口径裁决 | ✓ 251=191 grace+60 unknown，交集 0 | ✗ |
| F-110 | P1 | 持仓披露深度塌陷无旗标 | **OPEN** | ✗ | ✗ | ✗ |
| F-105 | P1 | forward summary JOIN 未去重 | **OPEN** | ✗ | ✗ | ✗ |
| F-106 | P1 | forward evaluate 重复计数 | **OPEN** | ✗ | ✗ | ✗ |
| F-107 | P2 | `computed_at` 不随 n_obs/end_date 变 | **OPEN** | ✗ | ✗ | ✗ |
| F-108 | P2 | `revisions.last_computed_at` 同名不同义 | **OPEN** | ✗ | ✗ | ✗ |
| F-109 | P2 | 修订表无 formula_contract / config_hash / 输入 hash | **OPEN** | ✗ | ✗ | ✗ |
| F-117 | P2 | 009605 有 3 个事件无对应净值观测对 | **OPEN**（新） | ✗ | ✓ 重建 undefined_reasons | ✗ 不进链 |
| F-118 | P2 | `cn_calendar` 无 2027 节假日表 | **OPEN**（新） | ✗ | ✗ | ✗ |

**计数（Stage 6.17 实际改动）**：FIXED 4（F-94 / F-111 / F-115 / F-116）+ OPEN 9（F-103 / F-110 / F-105 / F-106 / F-107 / F-108 / F-109 / F-117 / F-118）+ 沿续 2（F-112 / F-114）。**不宣称 114 项修复率**：F-01…F-93 沿用各轮表格，本轮未逐行复核。

**三态提醒**：
- F-94 的 FIXED 覆盖"事件选择与收益链"，不覆盖事件表覆盖率（175/9,219 只基金有事件记录）。
- F-111 的 FIXED 是"告警不再被转成技术失败"，不等于告警本身消失：`dsr_skill` 等 4 条 warning 仍在。
- F-115/F-116 都是**展示层绑定**，不改变发布事实与指标值。

