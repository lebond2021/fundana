# Stage 6.15 §7.3（F-93）前瞻修订与库存对账 · 只读取证

- 生成时间：2026-12-12T00:40+08:00（Asia/Shanghai）
- 目标库：生产 `fundana-api` 容器内 `/app/var/db/fundana.db`，全部以 `mode=ro` 只读打开
- 代码基线：`fundana/forward.py`、`fundana/migrations/0065_forward_revision.sql`、`fundana/api/server.py:1368-1375`、`fundana/daily.py:1072-1080`、`fundana/cli.py:1746`
- 结论性质：本文件只做取证，不改代码、不写库、不做 git 操作

## 0. 结论（先给）

1. **224,620 不是库存，是 `forward_observation JOIN forward_member` 的扇出网格。** 真实库存是 **201,192** 行，与 `forward_member` 的 distinct `(cohort_id,fcode)` 50,298 × 4 个 horizon 完全一致；`forward_observation` 的 `(cohort_id,fcode,horizon_days)` 主键无重复（distinct PK = 201,192）。
2. **23,428 的差额 100% 由 `forward_member` 一个 `(cohort,fcode)` 多行造成，可逐项闭合**：重复对 4,007 个，多出 5,857 行；每个 horizon 多 5,857 行，×4 = **23,428**。根因是 `forward_member` 主键为 `(cohort_id, fcode, role, matched_to)`，`control_risk` 同一 fcode 被多个 formal 匹配时产生多行，`control_style` 恒为 1 行。
3. **3,959 = 30d 已成熟行上的扇出增量**，不是新成熟：重复对里 30d 为 matured 的 2,476 对多出 **3,959** 行；30d 为 not_ready 的 1,531 对多出 1,898 行；其余 3 个 horizon 各多 5,857 行。`1,898 + 3×5,857 = 19,469`（not_ready 缺口），`3,959 + 19,469 = 23,428`（总缺口）。三式闭合。
4. **第二个等式 `1,722 + 222,898 = 224,620` 是恒等式，不构成独立验证**：222,898 = 224,620 − 1,722，是把台账 distinct 行数从扇出网格里减掉的混口径减法。两个等式共用同一个 224,620，互为同一错误的两种写法，不能互相印证。
5. **修订台账干净但语义偏窄**：1,722 行全部 `reason=cohort_freeze`、`horizon=30`、同一 cohort `20261112T073236-screen-34e360`、`prev_status=new_status=matured`、`is_initial=0`、`revision_no=1`、`computed_at` 只有 1 个取值。状态迁移 0 次，**全部是 value-only 修订**。
6. **修订表缺契约与输入 hash 字段**（18 列实测无 `formula_contract`/`config_hash`/`*hash*`），只能经 `publication_id → forward_cohort.freeze_json` 反查契约；当前 `inputs_version` 与 `publication_id` 取值相同（`4fa375a5…`），不是内容 hash。
7. **报告里「约 5pp 量级」不成立**：实测 `|Δ|` 最大 **1.003891pp**，均值 0.059646pp，≥3pp 为 0 条。8 只极值全部由 2026-12-11 新增净值日解释，独立复算一致（1e-6 内），非重述历史。
8. **成熟定义不含可执行性**：`_observe` 只判到期与样本量，不读申购/赎回状态。matured 22,903 条中，冻结日 `confirmed_no` 7 条、窗口内曾暂停赎回 72 条、曾封闭期 2 条、曾暂停申购 226 条、`lifecycle_state=TERMINATED` 4 条；2,314 条无任何 buyable 快照证据。

## 1. 三个口径必须先分清

| 量 | 定义 | 实测值 | 出处 |
| --- | --- | --- | --- |
| 库存 | `COUNT(*) FROM forward_observation` | **201,192** | `probe_forward_revision_reconciliation.py` / `inventory.observation_rows` |
| 库存（distinct 主键） | `COUNT(DISTINCT cohort_id||fcode||horizon_days)` | **201,192**（无重复） | 同上 `inventory.observation_distinct_pk` |
| 台账 | `COUNT(*) FROM forward_observation_revision` | **1,722** | 同上 `revisions.rows` |
| 网格 | `COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode` | **224,620** | 同上 `grid.join_all_rows`；API `/api/v1/forward/summary` 同值 |

`forward_member`：56,155 行 / distinct 对 50,298 / 重复对 4,007 / 重复多出 5,857 行。role 分布 `control_risk` 5,857、`control_style` 48,256、`formal` 2,042。

> 关键：`forward_member` 主键 `(cohort_id, fcode, role, matched_to)` 含 `matched_to`，所以同一控制基金被多个 formal 匹配时就是多行；`forward_observation` 主键不含 role，因此 join 必然扇出。API 的 `summary()`（`forward.py:566-569`）与 per-cohort 行、`revised_observations`（`forward.py:606-607`）都走这条 join。

## 2. 23,428 的逐项分解（可复核）

### 2.1 每个 horizon 的扇出量

```sql
SELECT o.horizon_days, COUNT(*) join_rows,
       COUNT(DISTINCT o.cohort_id||'|'||o.fcode) distinct_pairs
FROM forward_observation o
JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode
GROUP BY 1 ORDER BY 1;
```

| horizon | join_rows | distinct_pairs | 扇出增量 |
| --- | --- | --- | --- |
| 30 | 56,155 | 50,298 | 5,857 |
| 90 | 56,155 | 50,298 | 5,857 |
| 180 | 56,155 | 50,298 | 5,857 |
| 365 | 56,155 | 50,298 | 5,857 |
| 合计 | 224,620 | 201,192 | **23,428** |

### 2.2 扇出行落在 matured 还是 not_ready

```sql
WITH d AS (SELECT cohort_id, fcode, COUNT(*) mult FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)
SELECT COALESCE(o.status,'no_30d_row') st, COUNT(*) pairs, SUM(d.mult-1) extra
FROM d LEFT JOIN forward_observation o
  ON o.cohort_id=d.cohort_id AND o.fcode=d.fcode AND o.horizon_days=30
GROUP BY 1;
```

| 重复对在 30d 的状态 | 对数 | 多出行数 |
| --- | --- | --- |
| matured | 2,476 | **3,959** |
| not_ready | 1,531 | 1,898 |
| 合计 | 4,007 | 5,857 |

闭合校验：

- matured 缺口 = 26,862 − 22,903 = **3,959** = 2,476 个重复对在 30d matured 行上的多出量
- not_ready 缺口 = 197,758 − 178,289 = **19,469** = 1,898（30d 重复对多出）+ 3×5,857（90/180/365 全部重复对多出）= 1,898 + 17,571
- 总缺口 = 3,959 + 19,469 = **23,428** = 5,857 × 4

### 2.3 重复从哪来（根因）

| role | 行数 | 涉及 distinct 对 | 说明 |
| --- | --- | --- | --- |
| `control_style` | 4,007 | 4,007 | 每个重复对恒 1 行 |
| `control_risk` | 5,857 | 4,007 | 同一 fcode 被多个 formal 匹配 → 多行（`matched_to` 不同） |

重数分布：2 重 3,333 对、3 重 424 对、4 重 86 对、5 重 45 对……最高 39 重 4 对；`Σ(mult−1) = 5,857`。**全部重数都来自 `control_risk` 的 `matched_to` 维度，`control_style` 不贡献任何重数。**

### 2.4 第二个等式为什么是恒等式

`224,620 − 1,722 = 222,898`。也就是说 `1,722 + 222,898 = 224,620` 只等价于「台账行数 + （网格 − 台账行数）」，与 201,192、22,903 无关，任何数字代入都成立，**不提供任何一致性证据**。若要与库存对账，正确的恒等式是 `201,192 = 22,903 + 178,289 + 0`（`grid.status_by_horizon` 求和）。

## 3. 修订语义核查

### 3.1 台账画像

| 维度 | 实测 |
| --- | --- |
| 行数 / distinct observation | 1,722 / 1,722 |
| `is_initial` | 全 0 |
| `revision_no` | 全 1 |
| `prev_status` → `new_status` | 全 matured → matured，**状态迁移 0 次** |
| `reason` | 全 `cohort_freeze`（100%） |
| `horizon_days` | 全 30 |
| `cohort_id` | 全 `20261112T073236-screen-34e360` |
| `computed_at` | 全 `2026-12-11T22:00:28+08:00`（distinct=1） |
| `same_day_revision_of` | 全 NULL（无同日二次修订） |

### 3.2 字段完整性

| 字段 | NULL 数 | 结论 |
| --- | --- | --- |
| `prev_value` / `new_value` | 0 / 0 | 有旧值新值 |
| `prev_return_pct` / `new_return_pct` | 0 / 0 | 有旧新收益 |
| `prev_status` / `new_status` | 0 / 0 | 有状态 |
| `inputs_version` | 0 | 有，但取值唯一 `4fa375a5aab…` |
| `publication_id` | 0 | 有，同上唯一值 |
| `computed_at` | 0 | 有 |
| 契约（`formula_contract`/`config_hash`） | — | **列不存在**（PRAGMA 实测 18 列） |
| 输入 hash（内容级） | — | **列不存在**；`inputs_version` 是 publication 指针，不是 hash |

契约可经 `publication_id` 反查：`publication` 表 `4fa375a56aab495cada8a5ec5306e945` 存在，`run_id=20261112T073236-screen-34e360`、`created_at=2026-11-12T07:33:24+08:00`、`status=committed`、`formula_contract=fundana-risk-2026.11.5`、`nav_as_of=metric_as_of=2026-11-11`、`generation=84`；`forward_cohort.freeze_json` 侧另有 `config_hash=3396afe7421825f1c13a9f5b41b1048adf6b6fd880aa2770aac449cb573d69c1`、`code_version=0.1.0`、`risk_free_rate=0.0164`、`source=live`、`frozen_at=2026-11-12T07:33:24+08:00`。**即：契约可追溯，但不在修订行上，需两跳 join。**

一致性校验：`new_value` 与当前 observation 行逐字段比对 **1,722/1,722 完全一致**（mismatch=0）；`trail_orphan=0`；`mismatch_revno_vs_rows=0`（`revision_no` 与实际台账行数一致）。

### 3.3 幂等性抽检（5 只）

| fcode | horizon | `revision_no` | 台账实际行数 | 一致 |
| --- | --- | --- | --- | --- |
| 000015 | 30 | 1 | 1 | 是 |
| 000016 | 30 | 1 | 1 | 是 |
| 000024 | 30 | 1 | 1 | 是 |
| 000033 | 30 | 1 | 1 | 是 |
| 000037 | 30 | 1 | 1 | 是 |

对照组（同 fcode 未重算的 90/180/365）：`revision_no=0`、台账行数 0，一致。

**更强的幂等证据**：2026-12-11 22:00 那次全量 pass 覆盖 201,192 行（`last_computed_at` 全部落在 `22:00:14 ~ 22:00:42`），却只写了 1,722 条修订 —— 说明「同输入重复重算」不产生新行。直接证据：该 cohort 2,064 条 matured 中 300 条在 12-11 有新净值但 `growth_pct=0.0`，判定字段未变，`revision_no` 仍为 0、无修订行。

### 3.4 `computed_at` 与 `last_computed_at` 是否区分

| 项 | 实测 |
| --- | --- |
| `forward_observation.revision_no=0` | 199,470 行 |
| `forward_observation.revision_no=1` | 1,722 行 |
| `last_computed_at` NULL | 0 |
| `last_computed_at = computed_at` | 1,722（正是被修订的那批） |
| `last_computed_at ≠ computed_at` | 199,470 |
| `computed_at` 范围 | 2026-11-01T16:37:04 ~ 2026-12-11T22:00:28 |
| `last_computed_at` 范围 | 2026-12-11T22:00:14 ~ 22:00:42（单次全量 pass） |

语义区分成立：`computed_at` = 当前判定值产生时刻，`last_computed_at` = 最近一次求值时刻。

**但有一个口径瑕疵（300 条）**：`_write_observation` 只在 changed 时刷新 `computed_at`（`forward.py:134-163`）。那 300 条 `end_date` 已从 2026-12-10 推进到 2026-12-11、`n_obs` 20→21，`computed_at` 仍是 `2026-12-11T07:43:42+08:00`。也就是说 **`computed_at` 不标注 payload 的生成时刻，只标注判定字段的生成时刻**；把 `computed_at` 当「这一行何时算出」会差一天。

**API 侧口径错位**：`/api/v1/forward/summary` 的 `revisions.last_computed_at = 2026-12-11T22:00:28`，这是 `MAX(forward_observation_revision.computed_at)`（最后一次修订写入），不是 `MAX(forward_observation.last_computed_at)`（22:00:42，最后一次求值）。同名不同义。

## 4. 极值复核（|Δ| 最大 8 只）

Δ 分布（`new_return_pct − prev_return_pct`，n=1,722）：min −1.003891pp、max +0.403402pp、mean|Δ| 0.059646pp、max|Δ| **1.003891pp**。分桶 `<0.01pp` 188、`0.01–0.1pp` 1,245、`0.1–1pp` 288、`1–3pp` 1、`3–5pp` 0、`≥5pp` 0。

| # | fcode | horizon | 旧值(pp) | 新值(pp) | Δ(pp) | 原因 | 当日 growth | 真实证据 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 001751 | 30 | −1.579292 | −2.583183 | −1.003891 | cohort_freeze | −1.02% | 2026-12-11 新增净值日，独立复算一致 |
| 2 | 001752 | 30 | −1.635947 | −2.629424 | −0.993477 | cohort_freeze | −1.01% | 同上 |
| 3 | 675011 | 30 | −1.664111 | −2.558968 | −0.894857 | cohort_freeze | −0.91% | 同上；另 mdd 0.021432→0.025590 |
| 4 | 018596 | 30 | 0.954401 | 0.348674 | −0.605727 | cohort_freeze | −0.60% | 同上 |
| 5 | 018595 | 30 | 0.938996 | 0.333362 | −0.605634 | cohort_freeze | −0.60% | 同上 |
| 6 | 020582 | 30 | −1.547166 | −2.039430 | −0.492264 | cohort_freeze | −0.50% | 同上 |
| 7 | 162210 | 30 | −1.048423 | −1.523391 | −0.474968 | cohort_freeze | −0.48% | 同上 |
| 8 | 162299 | 30 | −1.076321 | −1.551154 | −0.474833 | cohort_freeze | −0.48% | 同上 |

8 只全部为 `control_style`，全部 `end_date 2026-12-10 → 2026-12-11`、`n_obs 20 → 21`。独立复算（`fund_nav_daily` 从 2026-11-12 起点链式累乘）对 8 只全部通过：`recalc_to_prev_end` 与 `prev_return_pct`、`recalc_to_new_end` 与 `new_return_pct` 均在 1e-6 内一致。**结论：Δ 完全由新增净值日解释，无历史重述、无数据修补迹象。**

## 5. 成熟定义核对

### 5.1 各 horizon 成熟数

| horizon | matured | not_ready | unverifiable | 到期日（最早 business_date 2026-10-30） |
| --- | --- | --- | --- | --- |
| 30 | **22,903** | 27,395 | 0 | 2026-11-29 |
| 90 | 0 | 50,298 | 0 | 2027-01-28 |
| 180 | 0 | 50,298 | 0 | 2027-04-28 |
| 365 | 0 | 50,298 | 0 | 2027-10-30 |
| 合计 | 22,903 | 178,289 | 0 | |

not_ready 的 reason 拆分：30d `horizon_not_elapsed` 27,272、`no_nav_after_cohort` 117、`insufficient_points_7<17` 4、`insufficient_points_12<17` 2；90/180/365 各 `horizon_not_elapsed` 50,181 + `no_nav_after_cohort` 117。90/180/365 全 0 与「最新 business_date 2026-12-10」自洽：最早 cohort 的 90d 到期日 2027-01-28 尚未到。

### 5.2 成熟行形态

- `n_obs` 分布：19→4,164、20→2,134、21→16,081、22→524（阈值 `expected = max(3, round(horizon×252/365×0.8)) = 17`，全部达标）
- `max_gap_days` 恒为 3（< grace 10，无 unverifiable）
- `computed_at` 分布：2026-12-10 有 20,839 条、2026-12-11 有 2,064 条 → **22,903 = 20,839 + 2,064**，即 mature 判定只发生在两个日期，与两次 `evaluate` 对齐

### 5.3 可执行口径是否与成熟一致：**不一致**

`_observe`（`forward.py:406-444`）只判到期与样本量，不读任何申购/赎回状态。以 `fund_buyable_daily`（295,286 行，覆盖 2026-10-31..2026-12-11，36 个快照日）核对 matured 22,903 条：

| 维度 | 取值 | 条数 |
| --- | --- | --- |
| 冻结日 `buyable_state` | `confirmed_yes` | 20,582 |
| | `confirmed_no` | **7** |
| | `no_snapshot` | **2,314** |
| 冻结日 `purchase_status` | 开放申购 | 12,439 |
| | 限大额 | 8,143 |
| | 无快照 | 2,314 |
| | 暂停申购 | **7** |
| 冻结日 `redemption_status` | 开放赎回 | 20,588 |
| | 无快照 | 2,314 |
| | 暂停赎回 | **1** |
| 窗口内曾出现 | 暂停赎回日 | **72** |
| | 封闭期日 | **2** |
| | 暂停申购日 | **226** |
| | 限大额日 | **9,753** |
| 无任何 buyable 证据 | — | **2,314** |
| `lifecycle_state=TERMINATED` | — | **4** |

无快照的 cohort 为 business_date `2026-10-30`（其 matured 2,314 条全无快照）与 `2026-11-19`（该 cohort 尚无 matured）。

另需澄清：`availability_state` 是**净值序列可用性**（AVAILABLE 8,889 / NO_VENDOR_NAV_SERIES 254 / NOT_CHECKED 72），不是申购赎回状态；`lifecycle_state` 分布 ACTIVE 8,019 / UNKNOWN 678 / TERMINATED 494 / NOT_EFFECTIVE 24（全量口径）。把 `availability_state` 当「可买」是口径误读。

## 6. 给 F-93 的取证结论（不改码）

| # | 事实 | 影响 |
| --- | --- | --- |
| 1 | `summary()` 与 per-cohort 行走 `JOIN forward_member`，返回 224,620 | 「库存 224,620」是扇出网格；真实库存 201,192。per-cohort `matured` 与 `revised_observations` 同样被放大（22,903→26,862、1,722→1,917） |
| 2 | 扇出根因是 `forward_member` 主键含 `matched_to`，`control_risk` 一基多配 | 修口径只需在 join 前对 `(cohort_id,fcode)` 去重，或在 `forward_observation` 上直查 |
| 3 | 修订行缺 `formula_contract`/`config_hash`/输入 hash | 契约需 `publication_id → publication/forward_cohort.freeze_json` 两跳反查；单表审计做不到 |
| 4 | `computed_at` 仅随判定字段刷新 | 300 条 payload 已变但 `computed_at` 停在 07:43:42；当作「行生成时刻」会误判新鲜度 |
| 5 | API `revisions.last_computed_at` 取的是修订表 `MAX(computed_at)` | 与 `forward_observation.last_computed_at`（22:00:42）同名不同义 |
| 6 | 成熟不含可执行性 | 7 条冻结日 `confirmed_no`、4 条 TERMINATED、72 条曾暂停赎回仍计 matured；「可持有前瞻」需另立字段 |
| 7 | 报告「约 5pp 量级」 | 实测 max|Δ| 1.0039pp；描述需更正 |

## 7. 不确定项（unknown，不推断）

1. **0065 之前的历史处理次数不可知**：`computed_at` 被覆盖，`last_computed_at` 由 0065 新建，旧 pass 次数无痕。可证的只有「至少一次全量 pass 在 2026-12-11 22:00」。
2. **该 cohort 42 条 matured 无 2026-12-11 净值的原因 unknown**（停牌 / 未披露 / 抓取缺失无法从库内区分）。
3. **2,314 条无 buyable 快照的 matured 是「真无申购数据」还是「快照未覆盖」unknown**：只能确认 2026-10-30 该日 `fund_buyable_daily` 无记录。
4. **`control_risk` 的 `matched_to` 语义**（同一控制基金匹配多个 formal 是否业务上应算多次）依据 DDL 与行分布推断，未逐条核对 `style_code`/`matched_to` 的业务含义。
5. **为何 22:00 出现一次非调度器发起的全量 `cohort_freeze` 重算**：`cli.py:1746` 不带 `--due-only` 即全量；scheduler 直到 22:42:17 才重启。发起方不在库内留痕，unknown。

## 8. 证据文件与复现

| 文件 | 内容 |
| --- | --- |
| `audit/2026-12-api-audit/stage615/probe_forward_revision_reconciliation.py` | 汇总探针（库存/网格/修订/Δ/成熟/可执行），输出主 JSON |
| `audit/2026-12-api-audit/stage615/forward_revision_reconciliation.json` | 结构化结果（9 个顶层段，24,911 字节） |
| `audit/2026-12-api-audit/stage615/_probe_fwd_fanout_proof.py` | 扇出分解证明（5,857×4、2,476/1,531、重数分布、role 归因） |
| `audit/2026-12-api-audit/stage615/_fanout_proof_raw.json` | 上述探针原始输出 |
| `audit/2026-12-api-audit/stage615/_probe_fwd_contract.py` | 修订行契约/输入 hash 缺失核查 |
| `audit/2026-12-api-audit/stage615/_probe_fwd_payload_drift.py` | 300 条 payload 漂移与 publication 元数据 |
| `audit/2026-12-api-audit/stage615/_probe_fwd_recalc.py` | top8 独立复算（链式累乘） |
| `audit/2026-12-api-audit/stage615/_probe_fwd_buyable.py` | 可执行口径核对 |
| `audit/2026-12-api-audit/stage615/_forward_summary.json` | `/api/v1/forward/summary` 实际响应（54,413 字节） |

复现：

```bash
cd /c/Users/nick/Documents/fund/fund
docker exec -i fundana-api python - < audit/2026-12-api-audit/stage615/probe_forward_revision_reconciliation.py \
  > audit/2026-12-api-audit/stage615/forward_revision_reconciliation.json
docker exec -i fundana-api python - < audit/2026-12-api-audit/stage615/_probe_fwd_fanout_proof.py
curl -s http://127.0.0.1:8091/api/v1/forward/summary > audit/2026-12-api-audit/stage615/_forward_summary.json
```

所有脚本内连接串均为 `sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)`，无任何写操作。