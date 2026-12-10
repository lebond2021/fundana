# 0046 运行快照不可变迁移与历史数据兼容验证（第五阶段）

生成时间：2026-12-08 16:40（Asia/Shanghai）
验证环境：隔离卷 `fundana-drill2`（由第四阶段 13:19 var 快照解出，schema 0043）+ 只读挂载生产卷 `fundana-var`；
镜像 `fundana:1.0.2-rc2`（id `sha256:19aa90b1…`，镜像内 121 个 `fundana/**/*.py` 与工作树 sha256 全等）。
**未写生产库、未停生产容器、未改生产指针。**

## 1. 迁移清单与依赖顺序

| 版本 | 作用 | 依赖 | 破坏性 |
| --- | --- | --- | --- |
| 0046_run_snapshot_immutable.sql | 建 `run_context_v2`/`universe_scope_v2`/`validation_batch`/`daily_lock`/`daily_lock_event`；`nav_cross_check` 加 `batch_id/run_id/date_class/source_vendor_b`；`publication` 加 `context_id`；`screen_run` 加 `context_id`；回填 `date_class='legacy'` | 0044/0045 的 `universe_scope`、`run_context` | 无 DROP；只加表/列/索引 + 一次 UPDATE 回填 |
| 0047_threshold_freeze_meta.sql | `screen_batch` 加 `freeze_status/freeze_detail_json`，历史有阈值行回填 `frozen` | 0046 | 只加列 |
| 0048_pool_gap_enrichment.sql | `run_context_v2` 加三池字段；`nav_gap_queue` 加 `reason/priority/next_attempt_at/gave_up_at/context_id` | 0046 | 只加列 + 默认值回填 |
| 0049_raw_evidence_gap.sql | 建 `raw_evidence_gap`/`raw_refetch_log` | — | 只加表 |
| 0050_publication_recovery.sql | 建 `publication_recovery`（向前重发审计） | 0046 的 `publication.context_id` | 只加表 |

依赖只有一条：0047 依赖 0046 建的 `screen_batch` 列检查、0048 依赖 0046 建的 `run_context_v2`、0050 依赖 `publication` 已存在。`db.migrate` 按文件名排序执行，实测顺序正确。

## 2. 老库一次迁移通过（0043 → 0050）

对 0043 快照执行 `db.migrate`：

| 项 | 值 |
| --- | --- |
| 迁移前 schema | `0043_publication_attempt.sql` |
| 本次应用 | 0044、0045、0046、0047、0048、0049、0050（7 个文件） |
| applied_at | 0044/0045 = 16:35:10，0046–0050 = 16:35:11（共约 1–2 s） |
| 迁移后 schema | `0050_publication_recovery.sql` |
| 建表结果 | `run_context_v2`、`universe_scope_v2`、`validation_batch`、`daily_lock`、`daily_lock_event`、`raw_evidence_gap`、`raw_refetch_log`、`publication_recovery` 全部存在 |

结论：**0043 生产库可直接迁移到 0050，无人工干预、无重建表**。

## 3. 历史数据兼容：只回填能证明的，其余明确标记

| 对象 | 处理 | 实测 |
| --- | --- | --- |
| `nav_cross_check` 历史行 | `basis IS NULL OR basis=''` → `date_class='legacy'`；`batch_id` 保持 NULL | 398,916 行标 legacy（含 2026-12-03/04/08 等旧口径行）；这些行**不进任何分母**，只在 `legacy_rows` 单列计数 |
| `run_context`（旧表） | 保留不删、不写入新值 | 旧表仍在；新代码读写都走 `run_context_v2`，旧表仅作历史核对 |
| `screen_run.context_id` | 新列留 NULL，不猜历史 | 0043 快照里的历史 screen_run 全部 NULL |
| `run_context_v2` | 不回填历史业务日 | 迁移后 0 行；历史运行由 gate 判 `validation_context` block（见 §4） |
| `fund_metric` | 不动；PIT 走 `metrics/pit.py` 的三级证据判定 | 见 `stage5_repair_report.md` F-08 |

**不允许"猜测式回填"**：历史运行既没有 context_id 也没有批次号，任何补写都是在伪造当时的可见状态。因此旧运行在门禁里一律按"缺证据"处理。

## 4. 回放一：事故快照（无上下文、无批次）必须被拦

同一份 0043 快照迁移到 0050 后，直接对事故运行 `20261208T073224-screen-75f289` 取证据（不搬生产数据）：

| 查询 | 结果 |
| --- | --- |
| `cross.batch_for_run(run, kind='daily')` | `None`（该运行没有批次） |
| `run_context_v2` 行数 | 0 |
| 旧门禁会读的证据 `summarize(business_date='2026-12-07')` | `total=0`、`comparable=0` |

即：**第四阶段看到的"24 行、0.00% 不一致"在事故当时根本不存在**（12-07 这个业务日在该库里没有任何校验行）。新门禁对此运行给出 `validation_context`（无不可变上下文快照）+ `validation_batch`（无本轮批次）两条 block，不会回退去读别的业务日。

## 5. 回放二：把生产 12-08 快照搬到迁移后库里重算

方法：只读挂载生产库 → 复制生产 `src_snapshot_status`（business_date=2026-12-08，30,099 行）+ 生产 `fund_nav_daily`（nav_date≥2026-10-01，含 12-07 的 7,763 行）→ 用新 `check_daily` 重算，得到批次 `daily-d4d0b1bf0d34f51f`（kind=daily，status=completed，rows=17,062，business_date=2026-12-08，nav_as_of=2026-12-07）。

### 5.1 逐只分类迁移矩阵（unit_nav 8,703 只）

| 生产原判 | 重算后 | 只数 |
| --- | --- | --- |
| pass | pass / same_day | 5,081 |
| **soft** | **date_shift / date_shift_confirmed** | **3,133** |
| soft | soft / same_day | 3 |
| date_shift | date_shift / date_shift_confirmed | 80 |
| mismatch | date_shift / date_shift_confirmed | 1 |
| mismatch | mismatch / same_day | 1 |
| stale | date_shift / date_shift_confirmed | 1 |
| undetermined | date_shift / date_shift_confirmed | 2 |
| undetermined | undetermined / undetermined | 56 |
| missing | missing / missing | 343 |
| missing_a | missing_a / missing | 2 |
| **合计** | | **8,703** |

### 5.2 两种口径的差

| 指标 | 生产旧口径 | 新口径（同一天同一批数据） |
| --- | --- | --- |
| 同日可比 | 8,218 | 5,085 |
| soft | 3,136（38.16%） | 3（0.06%） |
| 日期错位（date_issue） | 169（1.94%） | 3,302（37.94%） |
| 其中 confirmed | 113 | 3,246 |
| legacy 行 | 0（旧库无该列） | 0（本批不含旧语义行） |

**为什么第三阶段/第四阶段是 1.94% 而不是 37.94%**：旧的 soft 分支排在日期判定之前，3,133 条"数值精确等于 12-07 净值、却被标成 12-04"的行被软容差吞掉，既不算错位也不算冲突。新顺序先做"数值是否精确落在另一交易日"的硬证据判定，再退回容差。

**与第四阶段推算的 37.56%（3,269/8,703）不同**：第四阶段用的是 `date_a=12-04 且 value_a=nav(12-07)` 的过滤条件（3,130 只）+ 原 date_shift/stale 等；本轮按新口径 `date_class in (confirmed, undetermined)` 统计 = 3,246 + 56 = 3,302。差异来自分类集合定义，不是数据差异。按用户要求，37.56% 未作为验收阈值，验收以本轮真实回放值为准。

### 5.3 批次隔离验证

迁移后库里同时存在：旧口径 12-08 行 16,269（`batch_id IS NULL`、`date_class='legacy'`）与新批次 17,062 行。

- `summarize(batch_id=…)` 只读新批次（comparable 5,085）；
- `summarize(business_date='2026-12-08')` 取该业务日**最后一个** daily 批次，不重复累计；
- gate 通过 `batch_for_run` 定位批次，不会把旧行算进新批次。

## 6. 门禁在事故行上的结论（同一批数据）

`guard.precheck(screen_run=20261208T073224-screen-75f289, as_of=2026-12-07)`：

```json
{
 "ok": false,
 "problems": [
  "as_of_mismatch: screen_run nav_as_of=2026-12-04 != as_of=2026-12-07",
  "empty_boards: class=context_inconsistent formal=0 non_formal=2 指标日期越过筛选日：lookahead_rows=0，metric_lookahead 占 7492/10622"
 ],
 "counts": {"bond_stable":0,"bond_enhanced":0,"bond_core":0,"bond_core10":0,"bond_long":0,"bond_watch":2,"bond_locked":0,"bond_rookie":0},
 "formal_counts": {"bond_stable":0,"bond_enhanced":0},
 "formal_total": 0
}
```

两条都是本轮新增能力：`as_of_mismatch` 原本就有，但当时被 `--force` 与 `or biz` 回退掩盖；`empty_boards` 的正式榜判据是本轮 B2 修的（旧实现只有 8 个榜全空才检查，2 只观察榜能把 0 只正式榜盖住）。

## 7. 结论

1. **可迁移**：0043 → 0050 一次成功，7 个迁移文件、约 2 秒、无 DROP、无重建。
2. **可回放**：同一份生产快照在迁移后库里重算，逐只可对比（矩阵见 §5.1），差异全部可解释。
3. **不可变语义成立**：新批次与旧行共存但互不污染；历史运行没有证据就判 block，不用别的业务日顶替。
4. **回填克制**：只把能证明的旧行标 `legacy`（398,916 行），其余留 NULL；旧表保留不删。
5. **迁移只在隔离卷验证过**，生产迁移仍需单独批准（见 `stage5_production_readiness.md`）。

## 8. 校正（Stage 5.1，2026-12-08 21:00）

本节纠正 §5、§6 的归因与计数错误；原文保留以便追溯。

### 8.1 §6 的门禁结论属于早间失败轮，不是 Gen 94

- §6 引用的 screen_run 是 `20261208T073224-screen-75f289`：nav_as_of 2026-12-04、universe 8759、base_pass 0、formal 0。该轮 daily 在 `publish_precheck` 就失败（run notes=`publish_guard_precheck`），**从未进入 build/commit**，`publication_attempt` 里没有它的任何行。
- 真正的 Gen 94 是 `20261208T132728-screen-4553f3`：nav_as_of 2026-12-07、metric_as_of 2026-12-07、universe 8078、base_pass 3075、formal 160、locked 12、发布 48 只，publication `48069f312c1548bea388553e2815cfc2` committed 13:28:09，`publication_attempt.attempt_id=6`。
- 因此"新版门禁会拦下 Gen 94"不成立。Gen 94 从未在新门禁下运行（0045 库没有 context_id / validation_batch 列），按 §七.3 的规则只能标成"新证据缺失"，**不得补造 context_id 或 validation_batch**。逐字段证据见 `stage51/gen94_evidence.md`（23,038B）与 `stage51/gen94_evidence.json`（35,866B）。
- 两轮的真实差别不在门禁，而在输入：早间轮有效净值日被压回 12-04（覆盖率 94.17% 但 metric 只有 5.95%、lookahead 7492），下午轮用 12-07 有效日（覆盖率 92.64%、metric 96.53%、lookahead 0）。

### 8.2 §5.2 的 3246 是重复计数

§5.1 逐只矩阵的 confirmed 合计 3133+80+1+1+2 = 3217。§5.2 写 3246，是因为 `summarize` 把 `unit_nav` 与 `nav_date` 两个字段一起按 date_class 统计，同一批基金被 nav_date 行又数了一遍。已修：`by_class` 只统计 `field='unit_nav'`，全字段口径另存 `by_date_class_all`。

按修正后口径：date_issue = 3217 + 56(undetermined) = 3273，3273/8703 = **37.608%**，与 §四 的算术一致；原文 37.94% 作废。

### 8.3 37.61% 的主体不是供应商日期错位，是我们自己的 upsert 写旧了日期（F-24）

证据链：

1. `src_snapshot_status` 2026-12-08 的 30,099 行只引用了 2 个 raw 对象：30,000 行来自 13:25:02 抓的 `Fund_JJJZ_Data.aspx?t=8` 全市场快照（4,460,218B），99 行来自 07:30 的旧 body。
2. 直接解析 13:25 的原始响应：债基那批基金的日期列（第 5 列）是 **12-07**，值 0.9080 等；而库内同一行的 `nav_date_md` 仍是 **12-04**。
3. 根因在 `fund/fundana/collect.py` 的 collect_status upsert：`ON CONFLICT(business_date, code) DO UPDATE` 只更新 unit_nav / 状态 / raw_sha256，**漏了 nav_date_md 与 observed_at**。同日 07:30 与 13:25 两轮采集，值被刷成新的、日期留在旧的。
4. 跨源校验拿库内日期当"供应商自报日期"，于是把 3,133 只判成"日期错位"，并推出 37.9% 的异常率。

修复与重放（rc6 镜像 + 隔离卷，生产库只读挂载）：

| 口径 | pass | soft | mismatch | confirmed | suspected | undetermined | stale_snapshot | comparable | date_issue | 异常率 |
|---|---|---|---|---|---|---|---|---|---|---|
| A 新代码（读原始响应日期） | 16,547 | 0 | 0 | 0 | 29 | 56 | 7,816 | 8,273 | 85 | **0.98%** |
| B 关掉 raw 日期（等价旧行为） | 13,356 | 3 | 1 | 3,217 | 0 | 56 | — | 5,085 | 3,273 | **37.61%** |

B 行的 3,217 与 §四 的矩阵合计完全吻合，说明差异不是算法变化，而是"日期从哪里来"。A 行同时暴露两个此前没被计数的量：`stale_snapshot_date` 7,816（库内日期与原始响应不一致，修复 upsert 后应从根上消失）、`ambiguous_equal_dates` 4,212（同日数值同时等于另一交易日，属"数值巧合"而非错位）。

### 8.4 日期分类的证据标准（§三）

`check_daily` 分支顺序改为：`pass → alt_hits → soft → latest_v`，但 `alt_hits` 不再直接产出 `date_shift_confirmed`：

- 有可靠日期字段（原始响应日期、供应商自报日期）且与库内不一致 → 以日期字段为准；
- 仅"数值精确等于另一交易日" → `date_shift_suspected`，detail 记 `evidence=value_only`；
- 只有第三方来源（非 em_b1/em_b1_prev/em_pzd）同日同值佐证，才升为 `date_shift_confirmed`；
- 同日 pass 但数值也命中另一日 → 计入 `ambiguous_equal_dates`，不改判。

因此 `date_shift_confirmed` 在当前库里恒为 0（没有独立第三方净值源），异常率由 `suspected + undetermined` 组成，而不是靠重分类把异常率压下去。门禁阈值 `date_shift_ratio_max` 仍是 0.05，未改。

