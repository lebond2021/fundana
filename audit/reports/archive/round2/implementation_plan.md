# 最终实施任务书（implementation_plan.md）

- 版本：v2（第二轮反向审计后重写，替代第一轮实施建议）
- 适用代码：\`C:/Users/nick/Documents/fund/fund\`（Windows 11 + Docker Desktop，容器 \`fundana-api\`/\`fundana-scheduler\`）
- 迁移编号：现有最大 \`fundana/migrations/0043_publication_attempt.sql\`，**本计划从 \`0044\` 起**
- 原则：先修现有链路 → 再谈新增数据源；每个任务独立可回滚；任何改动不得削弱现有质量门禁
- 与第一轮的差异：**取消** \`source_health\` 新表、**取消** EM-03 盘中估值接入、**取消** 自建估值实施、**新增** 发布链路修复（T01–T06）

## 0. 总览

| 批次 | 任务 | 目标 | 前置 | 预计改动量 |
|---|---|---|---|---|
| **A（阻断，必须先做）** | T01 | freshness 单一事实来源 | — | 3 文件 / ~80 行 |
| | T02 | 覆盖率分母排除新基金 | — | 2 文件 / ~40 行 |
| | T03 | 跨源校验日期基准 | — | 2 文件 / ~70 行 |
| | T04 | \`fund_metric\` 按 as_of 计算 | T01 | 3 文件 / ~120 行 + 迁移 0044 |
| | T05 | 空榜硬失败 | T01/T04 | 1 文件 / ~20 行 |
| | T06 | 恢复发布 + 回填 | T01–T05 | 运维操作 |
| **B（可并行）** | T07 | 健康检查拆分 | — | 2 文件 / ~40 行 |
| | T08 | \`em_lsjz\` 翻页约束 | — | 2 文件 / ~50 行 |
| | T09 | 货基字段分流 | — | 2 文件 / ~60 行 |
| | T10 | 前端来源标签 + 契约测试 | — | 3 文件 / ~40 行 |
| | T11 | 容差分档 + 三态 | T03 | 2 文件 / ~90 行 + 迁移 0045 |
| **C（按需）** | T12 | EID 官方校验源 | T03 | 3 文件 / ~180 行 |
| | T13 | 门禁文案与 data_kind 契约 | — | 2 文件 / ~30 行 |
| | T14 | \`nav_gap_queue\` 验证与启用 | T07 | 2 文件 / ~40 行 |
| | T15 | 许可登记表 | — | 1 文档 |
| **D（暂缓）** | T16 | \`fund_estimate\` 表 | 用户确认 | 迁移 0046 |
| | T17 | 自建估值 → 改为事后归因 | T16 | 研究任务 |

**执行顺序硬约束**：A 批全部完成后才能开始 B 批的 T11（容差依赖 T03）；T16/T17 在用户明确批准前不得开工。

---

# A 批：修复发布链路（P0）

## T01 统一 as_of：freshness 只算一次

| 项 | 内容 |
|---|---|
| **目标** | 消除同一次 daily 内两处 freshness 计算导致 \`as_of\` 不一致，恢复发布 |
| **对应问题** | P0-01 |
| **涉及文件** | \`fund/fundana/daily.py:171\`（as_of 计算）、\`fund/fundana/screen/engine.py:1156-1158\`（重算）、\`fund/fundana/screen/engine.py:2145\`（\`nav_as_of = fresh.get(as_of)\`）、\`fund/fundana/publish/guard.py:86-92\`（比对） |
| **前置** | 无（可与 T02 并行，但二者都改 freshness 调用面，建议同批提交） |
| **数据结构** | 无表变更。\`run_screen\` 增加关键字参数 \`freshness_snapshot: dict\`（含 \`as_of/universe/coverage/by_date\`），\`screen_run\` 明细多写 \`freshness_source='daily'\` |
| **技术方案** | ① \`daily.py\` 只调一次 \`freshness.assess(...)\`，把整个结果对象传给 \`run_screen(cfg, as_of=..., freshness=snap)\`；② \`engine.py\` 里 \`if freshness is None: freshness = freshness_mod.assess(...)\`（保留独立调用能力给 CLI/测试），否则直接用传入值；③ \`engine.py:2145\` 的 \`nav_as_of\` 取传入快照的 \`as_of\`；④ \`guard\` 保持现有比对逻辑不变——它是"哨兵"，不要为了让哨兵闭嘴而改哨兵 |
| **潜在副作用** | ① 独立运行 \`python -m fundana screen\` 时行为不变（走 None 分支）；② 若 daily 与 screen 之间 fuse 再扩容，覆盖率会与快照不一致——这是**期望行为**（同一轮必须用同一份宇宙），需在日志里打印 \`universe_at_snapshot\` 与当前 \`universe\` 的差值 |
| **测试方案** | ① 单测：mock \`freshness.assess\` 返回 as_of=2026-12-07，mock \`run_screen\` 内部 fuse 扩容，断言 \`screen_run.nav_as_of==2026-12-07\`；② 集成：用 12-08 的数据回放（\`--as-of 2026-12-07\`），断言 guard 不再 \`as_of_mismatch\`；③ 回归 \`tests/test_freshness*.py\`、\`tests/test_screen*.py\` 全绿 |
| **验收标准** | ① 连续 3 个交易日 07:30/21:30 两轮 \`publication\` 均 committed；② \`run_stage\` 明细中 \`screen.nav_as_of == daily.as_of\`；③ 人为制造 universe 抖动，guard 不再报 as_of_mismatch |
| **开关/回滚** | 无需开关（纯内部一致性修复）。回滚 = revert 该 commit，行为回到"两处各算"，但**不要**用关闭 guard 的方式绕过 |
| **需用户确认** | 否 |

## T02 覆盖率分母排除"新进入且尚无净值"的基金

| 项 | 内容 |
|---|---|
| **目标** | 名录扩容不再拉低有效净值日 |
| **对应问题** | P0-02 |
| **涉及文件** | \`fund/fundana/freshness.py:44-52\`（\`_active_clause\`）、\`freshness.py:111\`（effective 计算）、\`fund/fundana/api/api_health.py\`（返回字段） |
| **前置** | 无 |
| **数据结构** | 无表变更；\`freshness.assess\` 返回增加 \`universe_used\`、\`excluded_new\`、\`excluded_reason\` |
| **技术方案** | 分母口径改为：\`first_seen_date <= 评估日 - N 个交易日\`（N 默认 5，配置项 \`freshness.new_fund_grace_days\`）且 \`status='active'\`。SQL 形如 \`AND (first_seen_date IS NULL OR first_seen_date <= :cutoff)\`。**注意**：\`first_seen_date\` 为空的存量基金必须计入（否则会漏掉全部历史基金） |
| **潜在副作用** | ① 极端情况：某基金确实已存在很久但 \`first_seen_date\` 为空 → 计入，正确；② 新基金在 grace 期内不参与覆盖率，但**仍参与筛选**（筛选看的是有没有净值，不是分母）——需在文档写明二者口径不同 |
| **测试方案** | ① 单测：universe 10 只，其中 2 只 \`first_seen=今日\`，断言 \`universe_used=8\`、\`excluded_new=2\`；② 回放 12-08：断言 12-07 覆盖率 ≥90%、effective=2026-12-07；③ 边界：全部基金都是新基金 → 不得除零，返回 \`None\` 并记 \`no_eligible_universe\` |
| **验收标准** | ① \`/api/v1/health/daily\` 返回 \`universe_used\`/\`excluded_new\`；② 12-08 回放 effective=12-07；③ 连续 5 日 universe 波动时 effective 单调不倒退（除真实数据缺失） |
| **开关/回滚** | 配置 \`freshness.new_fund_grace_days: 5\`，设为 0 即回到旧口径（临时救急用，不推荐长期） |
| **需用户确认** | **是**：grace 期取 5 个交易日是否合适（新基金建仓期通常 1–3 个月，5 日只是"避免当天入库即拉低覆盖率"，不是"建仓期豁免"） |

## T03 跨源校验：修正日期基准 + 识别中间态

| 项 | 内容 |
|---|---|
| **目标** | 让 \`nav_cross_check\` 真正比较"同一净值日"的数据；把"值前进/日期滞后"的中间态识别为 \`date_lag\` 而非 \`pass\` |
| **对应问题** | P0-03 |
| **涉及文件** | \`fund/fundana/validate/cross.py:86-190\`（check_daily）、\`cross.py:111-113\`（JOIN）、\`cross.py:143-153\`（date_lag 救援）、\`cross.py:36-47\`（compare） |
| **前置** | 无（T11 依赖本任务） |
| **数据结构** | \`nav_cross_check\` 增加列（迁移 0044）：\`nav_date_a TEXT\`、\`nav_date_b TEXT\`、\`same_vendor INTEGER DEFAULT 0\`；索引 \`(business_date, status)\` 已存在则复用 |
| **技术方案** | ① 写入时记录 \`nav_date_a\`（快照自报日期）与 \`nav_date_b\`（实际 JOIN 到的 \`fund_nav_daily.nav_date\`），二者不等直接判 \`date_lag\`；② date_lag 救援扩展：依次尝试 \`sd+1\`、\`sd+2\`…\`sd+soft_lag\`，命中即记 \`date_lag\` 并写 \`detail_json.matched_date\`；③ \`same_vendor\` 由 \`source_registry.yaml\` 的 \`vendor\` 字段推导（em_status_snapshot 与 em_nav_snapshot 同属 \`eastmoney\`） |
| **潜在副作用** | \`pass\` 数量会下降（预计 7,501 行转 \`date_lag\`），"跨源一致率"指标会变难看——这是**修正**不是**退化**，需在报告里同步说明 |
| **测试方案** | ① 单测：构造 a=NAV(d+1)、b=NAV(d) 的快照，断言 status=\`date_lag\` 且 \`detail.matched_date=d+1\`；② 用 12-04 的 4 只样本（720003/690002/890011/960029）回放，断言全部 \`date_lag\`；③ 断言 \`same_vendor=1\` 的行不计入"跨源一致率"分母 |
| **验收标准** | ① 12-04 批次重跑后，上述 4 行状态正确；② 新增 \`date_lag\` 行的 \`delta_abs\` 分布与 \`pass\` 明显分离；③ 报表"跨源一致率"只统计 \`same_vendor=0\` |
| **开关/回滚** | 迁移只加列（可空），回滚 = 停写新列，旧逻辑不受影响；不删列、不删数据 |
| **需用户确认** | 否 |

## T04 \`fund_metric\` 按 as_of 计算，恢复 PIT

| 项 | 内容 |
|---|---|
| **目标** | 指标层的 \`end_date\` 与筛选的 \`as_of\` 对齐，消除 \`metric_lookahead\` 全灭 |
| **对应问题** | P1-01（P0-01 的放大机制） |
| **涉及文件** | \`fund/fundana/metrics/*\`（计算入口）、\`fund/fundana/screen/engine.py:238-249\`（stale_days 判定）、\`fund/fundana/daily.py\`（metrics 阶段传参） |
| **前置** | T01（as_of 已统一） |
| **数据结构** | **迁移 0044**：\`fund_metric\` 主键扩为 \`(fcode, period_days, formula_contract, end_date)\`；保留最近 8 期（清理任务）。若 SQLite 改主键需重建表：\`CREATE TABLE fund_metric_new ... ; INSERT SELECT ...; DROP; RENAME\`，整个过程在单事务内，迁移前自动备份 \`fundana.db\` |
| **技术方案** | ① metrics 阶段以 \`as_of\`（而非 \`date.today()\`）作为 \`end_date\` 计算；② 写入用 \`INSERT ... ON CONFLICT(fcode,period_days,formula_contract,end_date) DO UPDATE\`；③ 读取时 \`WHERE end_date <= as_of ORDER BY end_date DESC LIMIT 1\`（每基金每周期取最近一期），禁止"取全表最新" |
| **潜在副作用** | ① 表体积增长（8 期 × 67k 行 ≈ 54 万行，可接受）；② 历史 \`end_date\` 不在交易日历上时需归一到最近交易日；③ 若 as_of 早于指标起始日，返回空 → 需在 screen 里降级为"指标缺失"而非"未来函数" |
| **测试方案** | ① 单测：写入 12-04 与 12-07 两期，\`as_of=12-04\` 只读到 12-04；② 回放 12-08：\`metric_lookahead\` < 100；③ 迁移幂等：重复执行不报错、不重复插行；④ 性能：读取 P99 < 200ms（现有索引 \`(fcode, period_days)\` 需扩为含 \`end_date\`） |
| **验收标准** | ① 同一 daily 内 \`metric_as_of == screen_run.nav_as_of\`；② \`base_pass_count > 0\`（正常日）；③ 迁移可回滚（保留 \`fund_metric_backup_0044\` 表 7 天） |
| **开关/回滚** | 功能开关 \`features.metric_multi_version\`（默认 false，灰度 1 周后开）；回滚 = 关开关 + 读旧表视图 \`fund_metric_latest\`（迁移中一并创建） |
| **需用户确认** | **是**：保留期 8 期是否够（约 2 个季度） |

## T05 空榜硬失败

| 项 | 内容 |
|---|---|
| **目标** | \`base_pass=0\` 时不再"静默出报告" |
| **对应问题** | P1-02 |
| **涉及文件** | \`fund/fundana/publish/guard.py:97-110\` |
| **前置** | T01、T04（否则正常日也会 base_pass=0，硬失败会天天拦） |
| **数据结构** | 无 |
| **技术方案** | \`precheck\` 增加：\`if screen_run.base_pass_count == 0: return fail("empty_selection", detail=...)\`；阈值可配 \`publish.min_base_pass\`（默认 1）。\`empty_selection\` 与 \`empty_boards\` 分开报，前者是"筛不出"，后者是"榜单全空" |
| **潜在副作用** | 极端行情下（全市场无合格标的）会拦发布——这是期望行为，但需人工放行通道：\`python -m fundana publish --force-empty --reason "..."\` 写入 \`publication_attempt.note\` |
| **测试方案** | ① 单测：base_pass=0 → fail；② base_pass=1 → pass；③ \`--force-empty\` 能放行且留痕 |
| **验收标准** | 用 12-08 的 screen run 回放，guard 返回 \`empty_selection\`；连续 5 个正常日不误拦 |
| **开关/回滚** | 配置 \`publish.min_base_pass\`，设 0 即关闭 |
| **需用户确认** | 否 |

## T06 恢复发布与历史回填（运维）

| 项 | 内容 |
|---|---|
| **目标** | 让 12-04 之后的报告补齐，指针指向最新 |
| **对应问题** | P0-01/P0-02/P1-01 的后果 |
| **操作** | ① 部署 T01–T05 后，先跑 \`python -m fundana daily --as-of 2026-12-07 --force\`（容器内）；② 检查 \`publication\` 状态与 \`pointer\`；③ 若 12-05/12-06 为周末则跳过；④ 重新触发 21:30 轮次验证幂等（应 \`skipped\` 不重复发布） |
| **前置** | T01–T05 全部上线 |
| **数据结构** | 无（回填产生正常 generation） |
| **副作用** | 一次性多出若干 generation；\`fund_nav_revision\` 可能新增记录（正常） |
| **测试** | 回填后 \`/api/v1/health/daily\` 五项 ok；\`/api/v1/publication/current\` 的 nav_as_of=12-07 |
| **验收** | 首页榜单日期 = 12-07；报告目录 \`reports/runs/<new>/revisions/<hash>\` 可访问；旧 generation 不被删除 |
| **回滚** | 指针可手动指回旧 generation（\`publish/pointer.py\` 已有能力），不删数据 |
| **需用户确认** | **是**：是否补发 12-05/12-06（若为周末则无意义） |

---

# B 批：数据质量与可运维性（可并行）

## T07 健康检查拆分：进程健康 ≠ 业务成功

| 项 | 内容 |
|---|---|
| **目标** | 业务失败不再把容器打成 unhealthy |
| **对应问题** | P1-03 |
| **涉及文件** | \`fund/deploy/docker/scheduler.py:214-220\`（\`--check\`）、\`scheduler.py\` 心跳写入（\`beat_payload\`） |
| **前置** | 无 |
| **技术方案** | \`--check\` 只判：① 心跳文件存在且 mtime < \`2×tick\`（60s）；② 进程可响应。业务结果写入心跳的 \`last_exit/last_error/last_run_at\`，由 \`/api/v1/health/daily\` 暴露。\`healthcheck\` 的 \`start_period\` 保持，\`retries\` 可降到 2 |
| **副作用** | 容器不再因业务失败变 unhealthy → 需要新的告警通道（否则业务失败无人知）。建议：\`ops_health\` 增加 \`last_exit != 0\` 的 \`warn\`，并在首页 banner 展示 |
| **测试** | ① 单测：\`--check\` 在 \`last_exit=1\` 时返回 0；② 心跳文件删除后返回 1；③ 心跳 mtime 改成 5 分钟前返回 1 |
| **验收** | \`docker inspect\` 在业务失败时仍 healthy；杀进程 30s 内 unhealthy；\`/api/v1/health/daily\` 能报 \`last_exit=1\` |
| **回滚** | 恢复旧 \`--check\` 逻辑（单函数） |
| **需确认** | 否 |

## T08 \`em_lsjz\` 翻页与 pageSize 约束

| 项 | 内容 |
|---|---|
| **目标** | 防止"调大 pageSize 静默少取" |
| **对应问题** | P1-04 |
| **涉及文件** | \`fund/config/source_registry.yaml:90-100\`（em_lsjz）、\`fund/fundana/fetch/parsers.py\`（\`_parse_lsjz\` 附近）、回补脚本 |
| **前置** | 无 |
| **技术方案** | ① registry 注释 \`# pageSize 硬上限 20，不可调\`；② 解析层返回 \`row_count\`，调用方在 \`row_count == 20\` 时继续翻页，\`== 0\` 或重复页终止；③ 回补按 \`startDate/endDate\` 切片（建议 30 天/片） |
| **副作用** | 回补请求数上升（1 年 ≈ 12 片 × N 页），需限速 2s/req |
| **测试** | ① 单测：mock 返回 20 行 → 触发下一页；返回 19 行 → 停止；② 回补 000003 近 1 年，与 \`em_pzd\` 差异 < 1% |
| **验收** | 回补行数正确；无重复/漏页 |
| **回滚** | 纯解析层改动，revert 即可 |
| **需确认** | 否 |

## T09 货币基金字段分流

| 项 | 内容 |
|---|---|
| **目标** | 防止货基"万份收益"被当净值 |
| **对应问题** | P1-05 |
| **涉及文件** | \`fund/fundana/validate/cross.py:230\`（\`_parse_lsjz\`）、\`fund/fundana/fetch/parsers.py\`（lsjz 解析）、\`fund/fundana/collect.py\`（写库分流） |
| **前置** | 无 |
| **技术方案** | 按 \`fund.type_text\` 含"货币"分流：\`DWJZ → gain_per\`、\`LJJZ → seven_day_yield\`、\`unit_nav=None\`；\`cross\` 对货基跳过 \`unit_nav\` 比较，改比 \`gain_per\`（容差按万份收益量级另设） |
| **副作用** | 当前宇宙无货基，行为不变；扩池时才有意义 |
| **测试** | ① 单测 000198：\`unit_nav is None\`、\`gain_per=0.2189\`；② 混合池回归：货基不产生 mismatch |
| **验收** | 解析结果符合语义；扩池演练无异常 |
| **回滚** | 配置 \`features.money_fund_split\`（默认 true） |
| **需确认** | 否 |

## T10 前端来源标签 + 契约测试

| 项 | 内容 |
|---|---|
| **目标** | 页面不再显示 \`em_b1\` 这类内部枚举 |
| **对应问题** | P1-06 |
| **涉及文件** | \`fund/web/app.js:174-175\`（\`NAV_SOURCE_LABELS\`）、\`fund/fundana/data_health.py:105-107\`（\`SOURCE_ALIASES\`）、新增 \`tests/test_source_label_contract.py\` |
| **前置** | 无 |
| **技术方案** | ① 前端补 \`em_b1: '东财快照'\`、\`em_b1_prev: '东财快照(前值)'\`；② API 返回 \`nav_source_label\` 字段，前端优先用它；③ 契约测试断言后端别名表 ⊆ 前端标签表 |
| **副作用** | 无 |
| **测试** | 契约测试 + 手工看页面 |
| **验收** | 任一基金详情显示中文来源；契约测试通过 |
| **回滚** | revert |
| **需确认** | 否 |

## T11 容差：AND 语义 + 分档 + 三态

| 项 | 内容 |
|---|---|
| **目标** | 让容差与净值量级匹配，减少"高净值标的等于无容差"和"低波动债基放过真差异" |
| **对应问题** | P0-03 的下游（**必须 T03 先上线**，否则调的是失真分布） |
| **涉及文件** | \`fund/fundana/validate/cross.py:18-22\`（常量）、\`cross.py:36-47\`（compare）、迁移 0045（\`nav_cross_check.status\` 允许 \`review\`） |
| **前置** | T03 |
| **数据结构** | 迁移 0045：\`nav_cross_check\` 增加 \`tolerance_profile TEXT\`；\`status\` 取值增加 \`review\`（SQLite 无枚举，加 CHECK 需重建表——可只加列，不改约束） |
| **技术方案** | 按 \`value_b\`（基准净值）分档，AND 语义：\`pass\` 需 \`delta_abs <= abs_tol AND delta_rel <= rel_tol\`；\`review\` 为放宽一档；否则 \`mismatch\`。分档：\`NAV<2 → (0.0005, 0.1%)\`、\`2≤NAV<5 → (0.002, 0.2%)\`、\`NAV≥5 → (0.01, 0.1%)\`。参数放 \`config/app.yaml\` 的 \`validate.cross.tolerance_profiles\` |
| **副作用** | \`pass\` 率下降、\`review\` 新增；门禁只对 \`mismatch\` 拦，\`review\` 进报表。需同步改 \`data_health\` 与前端的状态映射 |
| **测试** | ① 单测：三档边界值（0.0005/0.002/0.01）各 4 例；② 影子回放：用 12-04 批次重算，对比旧规则，输出混淆矩阵；③ 人工抽 30 行核对误报 |
| **验收** | ① 影子回放中 \`mismatch\` 与人工判断一致率 ≥90%；② 高净值 ETF 的 1.235 差异被判 \`mismatch\`；③ 债基 0.0008 差异在 \`NAV<2\` 档被判 \`review\` 而非 \`pass\` |
| **回滚** | 配置切回 \`legacy\` profile（保留旧 OR 规则 1 个版本） |
| **需确认** | **是**：分档阈值需业务确认（尤其 NAV≥5 档，场内 ETF 建议单独走"同源快照不比净值"策略） |

---

# C 批：按需

## T12 EID 官方校验源（按需调用，不进日常批量）

| 项 | 内容 |
|---|---|
| **目标** | 为 \`mismatch\` 提供官方裁决 |
| **对应问题** | E-01 的修正；P2-02/P2-03 |
| **涉及文件** | 新增 \`fund/fundana/fetch/eid.py\`、\`config/source_registry.yaml\`（新增 \`csrc_eid\`）、\`fund/fundana/validate/cross.py\`（裁决入口） |
| **前置** | T03 |
| **技术方案** | ① 注册表新增源，\`rate_limit: 6s\`（实测需 ≥6s）；② 解析按 P2-02 四陷阱处理（dict 行、成对去重、\`gb18030\`、货基 \`gainPer\`）；③ **只做按需**：\`python -m fundana verify --eid --codes ...\`，结果写 \`nav_cross_check\`（\`source_b='csrc_eid'\`），不进 daily |
| **副作用** | 无日常开销；手工调用有 6s/req 延迟 |
| **测试** | ① 单测三种基金（普通/货基/成对行）；② 用 12-07 的 6 只样本核对，与 em_b1 逐位一致 |
| **验收** | 000003/000005/000015/000074/000084/000606 的 12-07 值全部一致；清盘基金返回明确 \`not_covered\` |
| **回滚** | 不注册源即完全不生效 |
| **需确认** | **是**：是否接受 6s/req 的官方源限速（只影响人工核验） |

## T13 门禁文案与 \`data_kind\` 契约

\`publish/gate.py:533-535\` 的 \`valuation_unavailable\` 改为"本系统不采集盘中估值（策略决定）"；所有行情/估值类响应加 \`data_kind: official|estimate|quote\`，前端按此分色。**验收**：文案不含"fundgz 已下线"；API 响应含 \`data_kind\`。

## T14 \`nav_gap_queue\` 验证与启用

先查 U-01（为何 0 行），再决定：若 watchdog 未跑，接入 \`daily\` 的 gap 阶段；若条件过严，放宽 \`min_gap_days\`。**验收**：制造一只基金缺 3 天净值，24h 内自动入队并被回补。

## T15 许可登记表

新增 \`docs/source_licenses.md\`：源 / 域名 / 条款链接 / 允许用途 / 限速 / 联系人。**验收**：18 个源全覆盖，UNKNOWN 明确标注。

---

# D 批：暂缓（需用户明确批准）

## T16 \`fund_estimate\` 表（仅当决定接估值）

迁移 0046，表结构见 \`integration_audit_v2.md §4\`。**前置**：用户确认接 EM-03 或自建模型；否则不建。

## T17 自建估值 → 改为"事后归因"

现状：\`fund_holding_bond\` 1,900,540 行、最新 2026Q3、无久期/评级/票息/个券价格；\`market_index_daily\` 仅 4 条指数。**结论：不具备事前估值的数据基础。** 若要投入，先做"用季度持仓 + 指数收益解释已发生净值"的归因研究，验证解释力（R²）后再谈估值。**验收**：归因模型对 20 只债基的日收益 R² ≥ 0.6 才进入下一阶段。

---

# 附：验收总表

| 编号 | 验收信号 | 观测方式 |
|---|---|---|
| A-1 | 连续 3 日 07:30/21:30 均 committed | \`publication\` 表 + \`run_stage\` |
| A-2 | \`screen.nav_as_of == daily.as_of == metric_as_of\` | SQL 三表比对 |
| A-3 | \`metric_lookahead < 100\` | \`screen_decision.reason_codes\` |
| A-4 | \`base_pass_count > 0\` | \`screen_run\` |
| A-5 | 12-04 的 4 只样本状态 = \`date_lag\` | \`nav_cross_check\` |
| B-1 | 业务失败时容器 healthy | \`docker inspect\` |
| B-2 | 页面来源显示中文 | 手工 |
| B-3 | 容差影子回放误报 ≤10% | 人工抽检 30 行 |
| C-1 | EID 与 em_b1 逐位一致 | \`verify --eid\` 输出 |

# 附：风险登记

| 风险 | 概率 | 影响 | 缓解 |
|---|---|---|---|
| T04 迁移重建表期间写锁 | 中 | daily 卡住 | 迁移放在停调度窗口；先 \`PRAGMA wal_checkpoint(TRUNCATE)\`；备份 \`fundana.db\` |
| T02 改变分母后历史 effective 日漂移 | 高 | 报告日期变化 | 只在 \`features.freshness_new_universe\` 开启后生效；保留旧值于 \`detail_json\` |
| T11 分档阈值选错 | 中 | 误报/漏报 | 先 shadow 1 周，不改门禁；对比混淆矩阵 |
| T07 改健康检查后业务失败无人知 | 中 | 静默停摆 | 同步上线 \`/api/v1/health/daily\` 的 \`last_exit\` 告警 + 首页 banner |
| T12 EID 限速导致人工核验慢 | 低 | 体验 | 只对 mismatch 抽样，不全量 |


---

# 第三阶段执行回执（2026-12-08，对应 m03253）

本阶段不新增外部接口，只修故障。下表把本文档原任务表与第三阶段实际落地对齐，避免"计划里写了、实际没做"或反之。

## 落地对照

| 原任务 | 第三阶段状态 | 落点 | 与原计划的差异 |
| --- | --- | --- | --- |
| T01 发布链路：统一 as_of | **完成** | `fundana/runcontext.py`（新建）、`migrations/0044_run_context_and_cross_semantics.sql`、`daily.py:187`、`screen/engine.py` `run_screen(ctx=…)` | 原计划用 `features.*` 开关灰度；实际改为"同一轮强制一份快照"，开关只留 `universe.grace_days`/`max_stale_days` |
| T02 覆盖率分母 | **完成** | `runcontext.build_scope/classify`、`universe_scope` 台账 | 原计划"按 first_seen 排除 5 日"被否：新基金 estab_date 全 NULL，按发现日排除等于用分母掩盖缺口 |
| T03 指标日期对齐 | **完成** | `freshness.metric_coverage`（as_of 上界 + `lookahead_rows`）、`record_metric_as_of` | 原计划改 `fund_metric` 写入语义；实际不动表，只把"读"的边界收紧（PIT 数据保留） |
| T04 空榜归因 | **完成** | `publish/emptycheck.py`（新建）、`guard.py:107`、`daily.py:392-406` | 原计划只分"正常/异常"两类；实际分七类，其中 `context_inconsistent` 专门抓 lookahead |
| T05 跨源语义 | **完成** | `validate/cross.py` 重写（`date_shift`/`stale`/`undetermined`/`basis`/`pair_kind`） | 原计划改 `business_date` 语义；实际不改契约，新增列 + 新状态，旧字段保留 |
| T06 容差分档 | **完成** | `cross.compare(strict=…)`、`summarize`（soft/soft_ratio）、`gate.tolerance_soft_check` | 原计划"AND + 分档"；实际做成三档（pass/soft/mismatch），mismatch 集合与旧规则逐行相同 |
| T07 看门狗 | **沿用上一阶段** | `ops_health.py`、`scheduler.py` | 本阶段未改 |
| T08–T11 | **未做（本轮范围外）** | — | 任务书 §一 明确禁止接新源 |
| T12–T15 | **未做** | — | 同上 |
| T16/T17 估值 | **未做** | — | 任务书 §一 明确禁止 |

## 新增任务（原计划没有，本阶段必须补）

| 新编号 | 故障 | 处理 |
| --- | --- | --- |
| T18 | **阈值毒化批次**：`freeze_thresholds` 在空母体上估出全 NULL 阈值仍固化到 `screen_threshold`（batch `daily-2026-12-07-v11`，n=0） | `load_frozen` 把"全局 enter 全空"视为未冻结；`run_screen` 用 `usable_thresholds` 守卫，空母体跳过固化并记 `freeze_skipped=empty_mother` |
| T19 | **门禁按任务日查快照**：`run_context` 主键是 nav_date、`screen_run.business_date` 是任务日，按后者查不到就静默重算 | 新增 `runcontext.load_by_run`，`gate` 优先按 run_id 取快照，evidence 标明 `source=run_context/recomputed` |

## 与第二轮审计结论的差异（第三阶段复核）

| 第二轮结论 | 第三阶段复核 |
| --- | --- |
| 本轮请求 87（EM-03 41） | **92**（EID 30、EM-03 46、EM-02b 16）；87 是"已入 pcap 的 76 + 未入 pcap 的 16"之外的第三个数，属重复计数 |
| TX-03 只回最近 2000 根 | **不成立**：`year_all` 返回全历史（000001 6,045 行到 2001 年）；2000 来自被截断的 64KB pcap body |
| EM-03 缺失 39 只原因未定 | **已定**：35 只已清盘（`fund_lifecycle.status=liquidated`）+ 4 只后端收费份额（000108/000140/000160/000582），单码请求恒 123B 空载荷 |

## 第三阶段完成回执（最终，2026-12-08 12:5x）

| 交付物 | 状态 | 关键数字 |
| --- | --- | --- |
| `core_repair_plan.md` | 完成 | T01–T17 任务表 + A→D 依赖图 + R1–R4 回滚点 |
| `core_repair_report.md` | 完成 | 20,320 字符 / 13 节；结论先行 7 问 + 故障链证据 + 变更文件清单 |
| `regression_test_report.md` | 完成 | 基线 840 → 900 项 OK（skipped=11）；十项验收逐条对照；replay1–9 记录 |
| `tolerance_validation.json` | 完成 | 16,273 B / 2 个 measurement（pre_fix 生产库、post_fix 回放库）；R1⊂R0 实测成立（R1_pass_not_R0=0） |
| `production_readiness.md` | 完成 | 8 节：现状快照、8 项前置检查、部署命令、11 项验证、R1–R4 回滚、5 条待确认、24h 观察 |

**T18/T19 已从"新增任务"转为"已完成"**：T18 由 `usable_thresholds` + `load_frozen` 守卫 + `freeze_skipped` 落地（`tests/test_screen.py` +3）；T19 由 `runcontext.load_by_run` + 迁移 0045 + `daily.link_screen_run` 落地（`tests/test_runcontext.py` +1、`tests/test_batch_a.py` +2）。

**回放终态（replay9）**：21/21 阶段 ok、generation 94、`publication_id=baa3f7198bbf427094b380900c8e511e`、193.7 s；`run_context` nav_as_of = metric_as_of = 2026-12-07、universe 8,089、coverage 92.64%、`lookahead_rows=0`；`screen_run` base_pass 3,075 / formal 160 / locked 12 / published 48；`lifecycle` 阶段由失败转 ok。

**仍然不做**：接新 API、EM-03 盘中估值、自建估值模型/估值表、生产部署、生产库写入。估值相关（T16/T17）保持暂缓，理由见 `core_repair_report.md` §13。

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


