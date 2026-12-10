# 数据质量专项验证（覆盖率 / 缺口队列 / 空榜 / 跨源 / 阈值）

- 取证方式：只读生产库 + 隔离库探针（`stage4/coverage_q.py`、`gap_queue_probe.py`、`guard_matrix_probe.py`、`cross_stats.py`、`threshold_repro.py`）
- 未调整任何阈值、未排除任何基金、未修改生产数据

## 1. 覆盖率与基金池构成

12-07 `universe_scope` 9,215 行，by_reason：

| reason | 数量 | 含义 |
|---|---|---|
| included | 8,088 | 正常纳入 |
| discovered_today | 514 | 12-08 首次发现 |
| lifecycle_liquidated | 445 | 已清盘 |
| no_nav_never | 139 | 从未取得净值 |
| stale_no_nav | 28 | 长期停更 |
| grace_new_fund | 1 | 新基金宽限 |
| 合计 | 9,215 | |

覆盖率（同一时点、不同分母）：

| 指标 | 值 | 口径 |
|---|---|---|
| 成员纳入比例（**不是净值覆盖率**） | 8,088 / 9,215 = 87.77% | 分子是 `reason='included'` 的**成员数**，不是当日有净值的基金数；分母是 `universe_scope` 全部候选行 |
| 有效筛选基金池覆盖率 | 7,494 / 8,089 = **92.64%** | 发布实际采用 |
| 全市场 active 覆盖率 | 7,763 / 8,770 = **88.52%** | 健康端点 `recomputed` 口径，**未达 90%** |
| 新发现基金补全率（12-07 当日） | 269 / 514 = 52.3% | 其余 236 只从未有净值、9 只停在 12-04 |
| 连续未取得净值的 active 基金 | 1,007 只（last_nav < 12-07） | 其中 376 只从未有净值 |
| 12-04→12-07 单只单日缺口估算 | 491 对 | 不触发缺口队列（见 §2） |
| 数据缺口队列 | `nav_gap_queue` **0 行**（open 0 / resolved 0） | 见 §2 |

**两种有效净值日口径并存**：池口径 92.64%（发布用）vs 全活跃 88.52%（`health/daily.nav.recomputed` 用）。旧规则（`freshness.DEFAULT_MIN_NAV_COVERAGE=0.90`，`freshness.py:17`）按全活跃口径判 12-07 未有效 —— 这正是 12-07 21:30 跳过的原因，也是 12-08 13:24 必须 `--force` 才能发布的原因。**口径未统一前，「12-07 已有效」这个结论是口径选择的结果，不是事实。**

## 2. 新基金纳入机制与 grace 语义

模拟业务日 2026-12-09（`coverage_q.py` 只读推演）：

| reason | 12-09 预计 | 变化 |
|---|---|---|
| included | 8,366 | 514 只中 278 只转入 |
| grace_new_fund | 1 | 不变 |
| no_nav_never | **375** | 139 + **236**（新基金中从未有净值者） |
| stale_no_nav | 28 | 不变 |
| lifecycle_liquidated | 445 | 不变 |

关键问题（逐条回答第四节的 8 问）：

1. **514 只何时纳入**：269 只已有 12-07 净值 → 次日纳入；9 只停在 12-04 → 宽限期内纳入；**236 只从未有净值且 `estab_date` 为 NULL → 次日即判 `no_nav_never`，永久排除**。
2. **纳入后是否再破 90%**：**不会**。分母从 8,089 增至约 8,367，若分子（有净值）只增加 269，覆盖率 (7,494+269)/8,367 = **92.78%**，仍在 90% 之上（原文写「会跌破」是算术结论写反，已按实际分子分母改正）。真正的问题是 236 只永久排除会**人为抬高**后续覆盖率、把真实缺口藏起来。
3. **discovered_today 依据**：依据是「该 fcode 在 `fund` 表 `first_seen` = 本轮业务日」，**不是净值日**。因此不存在循环依赖，但存在「首次发现当天无论有无净值都不纳入」的一日延迟。
4. **139 只 no_nav_never 是否真实缺口**：是。139 只**全部从未有过任何净值**；其中 99 只 `estab_date` 为空，estab 范围 2002-10-23 – 2025-11-27。判定成立，但 `estab` 缺失使「是否该有净值」无法证伪。
5. **28 只 stale_no_nav 是否确实停更**：是。estab 2015-08-17 – 2025-09-01，last_nav 2016-09-27 – 2025-09-17（每日最多 1 只），最长停更约 10 年。
6. **grace_days=90 / max_stale_days=365 是否合理**：语义上合理（新基金 90 天建仓期、停更 1 年判死），但**两者都不解决「estab 为 NULL + 从未有净值」这一类**——它既不在宽限期内（无 estab 可算），也不满足 stale（无 last_nav），只能落 `no_nav_never`。
7. **是否存在长期缺数据被永久排除、从而人为提高覆盖率**：**存在**。236 只新基金 + 99 只无 estab 的老基金构成「不可证伪的排除池」；它们从分母消失，覆盖率数字因此更好看。
8. **生命周期/成立日/首次发现/应披露是否区分**：未完全区分。`fund.estab_date` 可为 NULL；`first_seen` 是发现日；`universe_scope` 只有 `estab_date/first_nav_date/last_nav_date/nav_on_date` 四个日期，**没有「应披露起始日」**，无法表达「成立未满 90 天」与「成立 5 年从无净值」的区别。

### 2.1 缺口队列专项（`nav_gap_queue` 长期为空）

机制本身有效（`gap_queue_probe.py`）：种 10 只缺 12-04 的基金 → 入队 10 → 一轮 `{attempted:10, resolved:5, still_missing:2, fetch_failed:3}` → 连续 5 轮失败后 `gave_up`，第 6 轮不再取用。

但生产长期 0 行，原因有三个**设计盲区**：

| 盲区 | 机制 | 证据 |
|---|---|---|
| 只按「整交易日塌陷」发现 | `collect.missing_nav_dates` 用 `covered/len(universe) < min_ratio(0.5)` 判缺口日 | 只有 1 只缺 12-07（ratio 0.9）→ 不入队 |
| 要求「前后都有净值」 | `ops_health.missing_codes_on` 需该日前有净值且后有净值 | 缺最新一日的基金永远抓不到 |
| 新基金无锚点 | 从无净值 → 前后条件都不成立 | 236 只永不入队 |

另：12-04→12-07 跨周末，`missing_nav_dates` 返回 `[]`，与生产 0 行**一致**。结论：**队列空不是「没有缺口」，是「缺口定义抓不到真实缺口」**。491 对单只单日缺口从未被排队。

## 3. 空榜门禁（`guard.precheck` + `emptycheck.classify` 集成矩阵）

| 场景 | 构造 | 结果 | 判定 |
|---|---|---|---|
| S1 | 全榜空、base_pass=0 | `ok=False, criteria_empty` | 正确 |
| S2 | metric_lookahead 3000/3000 | `context_inconsistent` | 正确 |
| S3 | screen status=failed | `compute_failed` + `screen_run_not_success` | 正确 |
| S6 | 榜单非空、status=running | `ok=False` | 正确 |
| S7 | nav_as_of 12-04 vs as_of 12-07 | `as_of_mismatch` | 正确 |
| S9 | nav_as_of 老 15 天 | `stale_as_of` | 正确 |
| S10 | 与 gen 94 榜单全同 | `ok=True`，仅 `duplicate_of_current` warning | 可接受 |
| S11 | universe 100 vs 历史中位 8245 | `universe_collapsed` | 正确 |
| **S4** | base_pass=0、formal=0，但 `bond_watch` 100 只 | **`ok=True`** | **盲区 A** |
| **S5** | base_pass=0、formal=0，但 `bond_locked` 结转 12 只 | **`ok=True`** | **盲区 B** |
| S8 | 榜单非空、metric_as_of 12-04 < nav_as_of 12-07 | precheck `ok=True` | **盲区 C**（由 gate 的 stale_publication 兜底） |

根因：`fund/fundana/publish/guard.py:104` 只在 `sum(counts.values()) == 0` 时调 `emptycheck.classify`；只要任一非正式榜（watch/locked/新锐/观察）非空，空榜归因**完全不触发**。

补偿控制：`publish/gate.py:637-658` 的 `stale_publication`（无有效净值日、日期不一致、metric 早于 nav 均 block）+ `gate.mode: strict`。因此盲区 A/B 的实际风险是「正式榜计算失败但非正式榜有历史结转 → 发布一个没有正式成员的版本」，会被 `no_formal_members`（gate，block）拦；盲区 C 被 `stale_publication` 拦。**矩阵证明的是 guard 单层不充分，不是系统可被绕过**。

## 4. 跨源校验与容差（10 问逐条）

| # | 问题 | 结论 | 证据 |
|---|---|---|---|
| 1 | 降级时 pair_kind 是否按实际供应商重定 | **否**，字面量 `"cross_source"` | `validate/cross.py:372,382`；`source_a` 恒为 `"em_pzd"`（:367） |
| 2 | 同源是否可能被计入 cross_source | **会**（dj_nav 403 降级 em_lsjz 时两者同属东财） | cross.py:340-355、372 |
| 3 | check_sample 是否硬编码 | **是**，且无 `a==b` 保护 | cross.py:364-373 |
| 4 | basis=NULL 旧行是否默认 same_day | **是**，并进 mismatch 分母（12-04 有 16,270 行 legacy 进入） | cross.py:515、520-522 |
| 5 | 同日重复补跑是否混入旧记录 | check_daily 先 DELETE 后写（幂等）；**check_sample 无 DELETE**，换源会双计 | cross.py:88-106、255-257 |
| 6 | 日期异常/missing 是否稀释错误率 | 不稀释（单独桶）；但 **missing 连 date_buckets 都不进**，对门禁完全不可见 | cross.py:456-458、522、529-530 |
| 7 | date_shift/stale/undetermined 是否被正确统计 | 部分正确；**soft 分支短路导致 date_shift 被吞**（见 §4.1） | cross.py:195-205 |
| 8 | R1/R4/legacy/soft 执行链是否与配置一致 | R0 先筛 mismatch，R1 只在剩余里二分 pass/soft；R1 失败落 soft 永不落 mismatch | cross.py:53-76、189-205 |
| 9 | soft_ratio_warn=0.40 是否掩盖新异常 | 实际 38.16%，距线 1.85pp；**3,130/3,136 条 soft 实为日期错位** | gate.py:312-331；cross_stats SQL-6 |
| 10 | require_cross_source=false 是否允许长期无独立校验 | **是**，只 warn 照常发布；仅 `status=="block"` 才 blocked | gate.py:550-554、1085-1087；commit.py:46 |

### 4.1 两个越界发现（比 10 问更严重）

**A. 门禁看错了日期。** `gate.py:491` 调 `cross_mod.summarize(conn, business_date=run_nav_as_of)`，`run_nav_as_of` 来自 `screen_run.nav_as_of`（12-07）；而 `check_daily` 写的是本轮 `business_date`（12-08）。实测 `nav_cross_check`：

| business_date | 行数 | pass | soft | mismatch | date_shift | stale | undetermined | legacy(pair_kind NULL) |
|---|---|---|---|---|---|---|---|---|
| 2026-12-08 | **17,062** | 13,356 | 3,136 | 2 | 80 | 1 | 58 | 0 |
| 2026-12-07 | 24 | 24 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2026-12-04 | 16,294 | 15,963 | 0 | 10 | 0 | 0 | 0 | 16,270 |

gen 94 的 gate 原文：「同源同日可比 **24 行**，不一致 0.00%；同日对齐 **0 只（0.0%）**」「日期错位 0 / 滞后 0 / 无法定位 0（占 **12 行** 0.00%）」——**当日 17,062 行校验一条没进门禁**，门禁只看了 12-07 的 24 行（且这 24 行实际是跨源抽样行，被计成「同源」）。

**B. soft 桶里装的是 date_shift。** `cross.py:195-196` 的 `elif status == "soft": soft += 1` 排在 197-205 的日期改判之前，**soft 永远没机会被改判**。3,136 条 soft 的 `date_a` 全是 12-04，其中 3,130 条的 `value_a` 精确等于 12-07 最新净值 —— delta 就是这两天的涨跌。若正确改判：`date_issue = 3,269/8,703 = 37.56%` ≫ 5%，`validation_date_alignment` 本应 **block**，实际报 1.60% pass。

### 4.2 五项比率（新段 = 12-07 起；旧段 = 更早）

| 指标 | 新 30d | 新 全量 | 旧 30d | 旧 全量 |
|---|---|---|---|---|
| unit_nav 总行 | 8,943 | 9,423 | 138,105 | 188,457 |
| 同源一致率 | 61.82%（5,081/8,219） | 61.82% | 99.98% | 99.88% |
| 独立跨源一致率 | 100%（240/240） | 100%（720/720） | 无样本 | 100%（9,925/9,925） |
| 日期异常率 | 1.55% | 1.48% | 字面 0（date_lag 1.32%） | 字面 0（date_lag 0.97%） |
| 可比覆盖率 | 94.59% | 94.86% | 97.77% | 93.94% |
| 无法验证比例 | 4.51% | 4.28% | 0.91% | 0.84% |

注：新段 61.82% 与旧段 99.88% **不可直接比较**——差异来自 R1 三档容差上线（soft 中间带全部落在新段），不是数据质量下降。跨源 100% 是抽样自选（30d 仅 240 行/12 只基金，且可比集取两侧交集，缺日不落 missing）。

legacy 判定：无专用字段，唯一判据 `pair_kind IS NULL` —— **382,647 行 / 338 个业务日 / 2024-08-09 – 2026-12-04**。这些行不应被表述为「经过严格同日验证」。

## 5. 阈值固化与历史指标

| # | 问题 | 结论 |
|---|---|---|
| 1 | 全部阈值为空 | `usable_thresholds`（`screen/engine.py:1026-1035`）是 `if not g.get("n"): return False` + `any(v is not None)`，扫 11 键；其中 `composite_floor=62.0`、`dynamic_inactive`、`style_floor` **恒非 None** ⇒ 实际退化为 `n>0`。实测 7 阈值全 NULL、n=100 仍 `usable=True` |
| 2 | 部分关键阈值为空 | 照常 freeze（写 NULL）→ `load_frozen` 仍返 dict → **永不重估**；缺 fee 等 6 维之一 → 该维 `threshold_unavailable` 被 k=5 静默吞掉（实测 5.0% 持有成本基金照常过门）；缺 `composite_min` → 每只恒 False，正式榜归零且不自愈 |
| 3 | 样本量不足 | 只有两处下限：`if not g.get("n")`（仅 global，n=1 也放行）与 `DYNAMIC_MIN_STYLE_N=15`（仅风格 scope）；`n = len(dyn_mother)`（12-07 批 universe 8078、global n=2202）；n=1..14 正常写库无统计下限 |
| 4 | 阈值计算失败 | 异常冒泡 → `daily.py:357-362` `finish_run(failed)`，不冻结不发布；空母体 → `freeze_skipped="empty_mother"`（`engine.py:1326-1327`）跳过冻结，但**该字段不落库**（screen_run 无 notes 列） |
| 5 | 配置版本变化 | `batch_id = daily-<as_of>-v11`（`daily.py:25-31`）**不含 config_hash**；freeze upsert 不更新 config_hash（`engine.py:997-1007`）；`load_frozen` 只 `WHERE batch_id=?` ⇒ 阈值与 run 脱钩（实测 2026-11-01-v9 有 4 个不同 run hash） |
| 6 | 同日多次重跑 | `DELETE + INSERT` 整批替换（`engine.py:1018-1021`），57 批里 42 行×53、35×3、28×1，无 84 行 ⇒ 不产生两套；同日重跑沿用第一次旧线 |
| 7 | 已存在的毒化批次 | live 库 4 批（`2026-11-01`、`-v3`、`-v4`、`-v4b`），每批 7 行全 NULL、n=9、scope 全 `bond_cash_enhanced`，被 `load_frozen:1053-1056/1062` 的 fallback 守卫整风格剔除 ⇒ 不会被选中；12-07 的 7 行 global 全 NULL/n=0 只在备份库 |

**T07 修复充分性判定：不充分。** 修复只在「7 个 enter 键全 NULL」时兜住；键集合不对称（写侧看 11 键含 3 个恒非 None 元数据，读侧只看 7 键）意味着「只缺 1 个键」会永久冻结在坏线上。12-07 的自愈是**巧合**，不是设计保证。

**fund_metric 单行覆盖（PIT）**：PK `(fcode, period_days, formula_contract)` 无 as_of；218,052 行 / 8,116 只 / 3 契约；同键多行组数 = **0**（严格单行）。`as_of=2026-11-20` 时 365 天口径 **7,996/8,116 行 `end_date > as_of`**（最远 12-07）。本轮已修 `freshness.py:201-203` 加 `end_date<=?` 上界（实测 `lookahead_rows=7996`）；但 `engine.py:112-114` 加载指标**无 as_of 过滤**，`fund_metric_daily`（291,528 行 / 12 个 as_of）**读端为零**。

**结论：本轮指标日期一致性已修；完整 point-in-time 历史版本能力尚未实现。二者不可混为一谈。**

## 6. 专项结论表

| 专项 | 结论 | 严重度 |
|---|---|---|
| 覆盖率 | 池口径 92.64% 达标，全活跃 88.52% 未达标；口径未统一 | P1 |
| 新基金纳入 | 236 只 `estab=NULL` + 无净值 → 永久排除，人为抬高覆盖率 | P1 |
| 缺口队列 | 机制有效但只抓整交易日塌陷；491 对单只缺口从未入队 | P1 |
| 空榜门禁 | S4/S5 两处非正式榜掩盖正式榜归零；S8 靠 gate 兜底 | P1（guard 层） |
| 跨源校验 | 门禁看错日期（24 行 vs 17,062 行）；soft 吞 date_shift（37.56% 应 block） | **P1 高** |
| 容差 | R1 上线后新段 61.82% 不可与旧段 99.88% 比较；soft 38.16% 距线 1.85pp | P2 |
| 阈值固化 | usable 被元数据架空；k=5 吞缺失维；config_hash 脱钩；无 MIN_GLOBAL_N | P1 |
| PIT | 未实现；`fund_metric_daily` 已有数据但无人读 | P1 |

## 附录 B：统计口径校正（2026-12-08 第五阶段 C 批）

本节只校正**数字的语义**，不改动前面各节的取证与结论；原始测量值未变，变的是标签与算术。

| # | 原文 | 校正后 | 依据 |
|---|---|---|---|
| 1 | 「全部应采集覆盖率 8,088 / 9,215 = 87.77%」 | 这是**成员纳入比例**（分子 = `reason='included'` 的成员数 8,088；分母 = `universe_scope` 全部候选行 9,215），**不是净值覆盖率**。当日真实净值覆盖率是 7,494 / 8,089 = 92.64% | 生产库 `universe_scope` 12-07 by_reason 合计 9,215（included 8,088 + discovered_today 514 + lifecycle_liquidated 445 + no_nav_never 139 + stale_no_nav 28 + grace_new_fund 1）；`run_context` 12-07 covered_on_as_of=7,494 / universe_size=8,089 |
| 2 | 「纳入后是否再破 90%：会 … (7,494+269)/8,367 = 92.8%」 | **不会跌破 90%**。92.78% 仍在门槛之上；原句「会」与紧随其后的算式自相矛盾 | 7,494+269=7,763；7,763/8,367=92.78%。原文算术正确、结论词写反 |
| 3 | 「存在 10 项 P1」 | **11 项 P1（F-01～F-11）** | `remaining_findings.md` P1 表实际列出 11 行 |

**为什么这三处必须改**：第 1 条把「成员纳入比例」叫作覆盖率，会让读者以为 12-07 只有 87.77% 的基金有净值，从而错误地把「92.64% 达标」当成口径作弊；实际 8,088 是分类计数，与净值无关。第 2 条若照原文写进结论，会推出「扩容后必然跌破 90%」的错误预判。第 3 条影响 P1 关闭率的计算基数（第五阶段 `findings_closure_matrix.md` 以 11 项为分母）。

**没有改的部分**：§1 表中「全市场 active 覆盖率 7,763 / 8,770 = 88.52%」「新发现基金补全率 269 / 514 = 52.3%」「491 对单日缺口」等数字经复核与生产库一致，保持原样。
