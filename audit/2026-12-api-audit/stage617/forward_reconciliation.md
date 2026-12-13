# Stage 6.17 · F-105~F-109 前瞻统计对账与根因（只读）

采样：2026-12-13，库 `/app/var/db/fundana.db`（容器 fundana-api，mode=ro，保留 WAL），镜像 fundana:1.0.28 / schema 0067，max_nav_date=2026-12-11。
代码基准：本地 checkout HEAD `5d86614`（镜像内 forward.py 未逐行 diff，行号可能偏移，标 unverified）。
SQL 复核：`verify_forward_probe.py` 在容器内重跑 JSON 中全部 14 条 SQL，**14/14 通过**（由 `verify_forward_reconciliation.py` 生成）。

## 0. 结论

1. **201192 / 224620 / 23428 三个数字全部可复现，且是同一口径下的三件套**：`created_at < '2026-12-12'` 的 24 个 cohort，observation 行数 / JOIN member 后的行数 / 两者之差。差额 100% 是 JOIN 扇出，不是缺行：member×(4 horizon) 笛卡尔 = 54,516×4 = 218,064 = observation 行数，观测网格完整。
2. **F-105 是"上游合法重复 + 下游无收敛"**：`forward_member` 的 PK 含 `role, matched_to`，control_risk 按被匹配的 formal 展开，同一 (cohort,fcode) 最多 39 行；`forward.py:566-569` 只按 (cohort_id,fcode) JOIN，不带 role 条件、不去重 ⇒ 每条 observation 被复制。当前扇出 +24,516 行（+11.2%），对外 matured 从 24,979 变 29,162（+4,183，+16.7%）。
3. **F-106 是"同一 observation 被算 N 次、计 N 次"**：`forward.py:484-485` 取 members 无 DISTINCT，`:497-506` 逐 member×horizon 累加 counts。生产日志自带证据：run_stage 12-12T13:04:01 记 members=2,245 / not_ready=8,980，实际 observation 只有 2,109 / 8,436（+544）。因写入是 UPSERT + 变化门禁，库内**看不到**重复行，问题只在计数与无谓 IO（_series 60,645 次 vs 唯一 code 54,516 次）。
4. **matured 不是终值**：1,722 条 matured 观测在 12-11T22:00 那轮被改值（占当时 matured 的 6.9%），收益变动平均绝对 0.0596、最大 −1.0039 个百分点；`forward.py:545-546` 注释自认 1,722/26,862。
5. **三个时间字段语义混用**：`computed_at` = 值变化时刻、`last_computed_at` = 最后一次重算、`revisions.last_computed_at` = MAX(revision.computed_at)。197,394 行 `last_computed_at > computed_at`，其中 167,319 行 end_date 已晚于 computed_at 日期（最大漂移 40 天）。
6. **无输入指纹**：observation / revision 两张表都没有 input_hash / nav_as_of / formula_contract / config_hash / code_version；`inputs_version` 只是 publication_id 或 run_id。同一 cohort 当日两次 evaluate 在台账中只留 1 条 revision（第二次无判断变化），重复求值不可审计。
7. **对外三个数字口径互不一致**：`/api/v1/forward/summary` 的 matured 29,162（扇出）vs `/api/v1/strategy/evidence` 的 matured_cohorts 24,979（其实是观测行数，不是 cohort 数）vs 库内唯一键口径 24,979（全 role）/ 1,440（formal）。

## 1. 复现三数字（同一 SQL，两个时点）

| 指标 | SQL | 复现（24 cohort as-of 12-12） | 当前同 SQL（26 cohort） | 差 |
|---|---|---|---|---|
| observation 行数 | `COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id WHERE c.created_at<'2026-12-12'` | **201,192** | 218,064 | +16,872 |
| JOIN member 行数 | 上式再 `JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode` | **224,620** | 242,580 | +17,960 |
| 扇出增量 | 两者相减 | **23,428** | 24,516 | +1,088 |

- +16,872 = 12-12 新建两个 cohort（`20261212T130215-screen-5606b7`、`20261212T225733-screen-d8fcf4`）各 8,436 行；+1,088 = 这两个 cohort 各自的扇出 544×2。**纯时间差，SQL 未变。**
- 反例：若用 `computed_at < '2026-12-12'` 切，得到 199,116 / 222,320 / 23,204 —— 12-12 那轮重算把部分行 computed_at 前移，行被推出边界。**as-of 必须用 cohort.created_at，不能用 computed_at。**

## 2. 库内真实分母（2026-12-13）

| 对象 | 行数 | 唯一键 | 备注 |
|---|---|---|---|
| forward_cohort | 26 | 26 cohort_id | 25 正式 + 1 同日修订（is_revision=1，revision_of=20261212T130215-screen-5606b7） |
| forward_member | 60,645 | 54,516 (cohort,fcode) | formal 2,138（无重复 pair）/ control_style 52,378 行 = 52,378 pair / control_risk 6,129 行 = 4,207 pair |
| forward_observation | 218,064 | 218,064 (cohort,fcode,horizon) | 30d matured 24,979 + 30d not_ready 29,537 + 90/180/365d 各 54,516 not_ready |
| forward_observation_revision | 20,670 | 20,670 observation_id | 每 observation 恰好 1 条（k=1），覆盖 4 个 cohort，每 cohort 1 个时间戳 |

交叉校验：`member_pairs × 4 = 218,064 = observation 行数` ⇒ 网格完整；无孤儿（obs 无 member 0、无 cohort 0、member 无 obs 0）。

## 3. 重复结构（F-105 的上游）

- `forward_member` PK = (cohort_id, fcode, role, matched_to)（0011 DDL），**role 与 matched_to 在键里** ⇒ 同一 (cohort,fcode) 多行是设计内行为。
- 重复对 4,207，多出 6,129 行；最高重数 **39**（`003037`、`710301`，出现在 20261101T143258-screen-a4991b 与 20261101T163244-screen-ac9b26）；涉及 873 个 code。
- 重数分布：2→3,489 / 3→458 / 4→86 / 5→51 / 6→29 / 7→29 / 8→13 / 10→3 / 11→8 / 13→8 / 15→4 / 23→6 / 28→2 / 29→2 / 39→4。
- 组合：control_style 独占 48,171 对、control_style+control_risk 4,207 对、formal 独占 2,138 对（formal 与 control 不重叠）⇒ **按 role 拆统计不可加**（23,539+2,631+1,440=27,610 > 24,979）。

## 4. 成熟唯一观测：A / B / 字面口径

| 口径 | 定义 | SQL 要点 | 值 |
|---|---|---|---|
| **A** | status='matured' 且 target=business_date+horizon ≤ 今天 且 n_obs>0 且 total_return 非空 且 end_date>business_date | observation 三列 PK 即唯一键，distinct = 行数 | **24,979**（全 30d） |
| **A 字面** | 去掉 status / total_return 门禁（只要求到期 + 有后续净值） | 同上删两条件 | **27,050** |
| **B** | A 再限定 `c.is_revision=0` | A + is_revision=0 | **24,979**（Δ=0） |
| **A_formal** | A 再限定 `m.role='formal'` | JOIN member | **1,440** |

- **A − B = 0**：唯一修订 cohort（20261212T225733-screen-d8fcf4）成熟行数为 0，所以"是否正式 cohort"当前不改数字，但口径必须保留（D-71）。
- **A 字面 − A = 2,071**，来源两条：
  - 2,065 行 = cohort `20261116T073231-screen-107e1d`（business_date 2026-11-13，30d target=2026-12-13=今天，但 max_nav_date 只到 2026-12-11）⇒ `horizon_not_elapsed`。**日历到期 ≠ 可判定成熟。**
  - 6 行 = `insufficient_points_7<17`（4 行）+ `insufficient_points_12<17`（2 行），分布在 20261101T143258-screen-a4991b（3）与 20261101T163244-screen-ac9b26（3）的慢披露基金。
- 对外该报哪个：`matured_formal_observations = 1,440`（分母 2,138 formal×30d）；全 role 的 24,979 必须注明"按 role 不可加、且 1,722 条已被重算改值"。

## 5. 时间语义

`forward_observation` 现有时间/窗口列：`computed_at`、`last_computed_at`、`start_date`、`end_date`、`n_obs`、`max_gap_days`、`start_lag_days`、`revision_no`；`forward_observation_revision`：`computed_at`、`inputs_version`、`publication_id`、`reason`、`revision_no`、`is_initial`、`same_day_revision_of`。

| 概念 | 现有字段 | 能否区分 |
|---|---|---|
| last_attempted（最后一次尝试求值） | `last_computed_at` | 部分：有最后时刻，无次数、无历史 |
| last_computed（本次算出的值） | 无 | **否**：值不变时不落任何行 |
| last_value_changed（判断变化） | `computed_at`（列名 computed 与语义 value-changed 不符） | 是 |

- 漂移规模：`last_computed_at > computed_at` 共 **197,394** 行（matured 21,181 / not_ready 176,213）；not_ready 中 end_date 晚于 computed_at 日期者 **167,319** 行，最大漂移 **40 天**。
- 样本（n_obs/end_date 漂移、computed_at 冻结）：
  - `20261101T143258-screen-a4991b|000015|90` n_obs=30 end=2026-12-11 computed_at=2026-11-01T16:37:04 last=2026-12-11T22:00:14
  - `20261101T143258-screen-a4991b|000016|90` n_obs=29 end=2026-12-11 同上
  - `20261112T073236-screen-34e360|000070|30`（matured）n_obs=21 end=2026-12-11 return=−0.4312138829 computed_at=2026-12-11T07:43:42 last=2026-12-11T22:00:28；同形 000084/000128/000129/000139/000141
- "computed_at 变但经济值未变"：库内 **0 行**，且**结构性不可能出现** —— `record_revision` 只在 JUDGMENT_FIELDS(status,total_return_pct,annual_dec,mdd_dec) 变化时写（forward.py:60, :201），computed_at 也只在同一条件前移（:148-149）。最近的类比是 1,722 条 matured→matured，但它们的收益**都变了**（差 min −1.0038912215 / max +0.4034022329 / 平均绝对 0.059645971，相同值 0 条），样本 `20261112T073236-screen-34e360|001751|30`：n_obs 20→21、end 12-10→12-11、收益 −1.5792920098→−2.5831832313。

## 6. 输入留痕

- `formula_contract / config_hash / input_hash / nav_as_of / formula_version` 在 observation 与 revision 上**全部不存在**；只有 `forward_cohort.formula_contract` 列与 `freeze_json`（formula_contract=fundana-risk-2026.12.1、config_hash=6d074436…b48e8c、code_version）在 cohort 级存在。
- 最小新增列与写入点：

| 表 | 新增列 | 写入点 |
|---|---|---|
| forward_observation | `nav_as_of`、`input_hash`、`formula_contract`、`last_attempt_at`、`touch_count` | `fundana/forward.py:134-163`（_write_observation 的 payload/cols；:145-146 已刷 last_computed_at，可同处加 attempt/touch） |
| forward_observation_revision | `input_hash`、`nav_as_of`、`formula_contract`、`config_hash`、`code_version` | `fundana/forward.py:233-246`（INSERT 列表）；版本透传在 `:494-496`，来源 `:334-339` 的 freeze_json |
| 约束 | `UNIQUE(observation_id, revision_no)` | 迁移 `0068_forward_input_provenance.sql`（当前 idx_fwd_rev_obs 是**非唯一**索引） |

- 重复 evaluate 的实际痕迹：每 observation revision 条数全部 k=1（20,670/20,670，max=1），同 observation 同日多 revision **0**，4 个 cohort 各 1 个时间戳 ⇒ **不可审计**。唯一可见证据是 run_stage 的计数虚高（见 §7）。

## 7. API / 前端读取路径

| 入口 | 代码路径 | 实际统计 | 线上值 | 库内真值 | 判定 |
|---|---|---|---|---|---|
| `/api/v1/forward/summary` | `server.py:270-271 → :1368-1375 → forward.py:534-628` | JOIN 后的 rows（:566-569, :604-607） | cohorts 25、matured_formal 1,440、Σstatus matured 29,162 / not_ready 204,438、Σrevised 13,197 | matured 24,979、非修订行 209,628、revised 12,234 | **不一致**（+4,183 / +23,972 / +963） |
| 同上 revisions 块 | `forward.py:550-554` | `MAX(computed_at)` | last_computed_at 2026-12-12T22:59:18 | 最后一次重算 22:59:19 / 22:00:42 | 字段名与语义不符 |
| `/api/v1/strategy/evidence` | `server.py:296-297 → strategy_evidence.py:101-105 → :139` | `COUNT(*) WHERE status='matured'` | matured_cohorts **24,979**、total_observations 218,064、forward_cohorts 12 | 24,979 是观测行数；cohort 25/26 | **同名不同义** |
| `/api/v1/forward/cohorts` | 不存在 | — | 404 | — | 前端只能拿 summary 的行 |
| `/api/v1/funds/{code}` | `server.py:1620-1626`（只 JOIN cohort） | 无 member JOIN | — | — | 无扇出，正确 |
| 前端 | `web/app.js:491,499,501,510,535-543,548,558,4334-4339` | 直接消费 status_counts 与 matured_formal_observations | 「成熟正式观测」1,440；每行「成熟 X · 未到期 Y」为扇出值 | — | 标题数对、明细数错 |

下游：`screen/objective.py:48`（值正确）、`publish/gate.py:887`（独立 COUNT matured=24,979，含 control role）、`gate.py:1495-1504`（1,440 对账）、`builder.py:551-554,637,765`、`report_v2.py:718,739,763,1017,1126,1158`。

## 8. 根因清单（可直接落到 file:line）

| finding | file:line | 关键 SQL / 机制 | impact |
|---|---|---|---|
| F-105 JOIN 扇出 | `forward.py:566-569`（消费 :570-575, :586-587, :604-607） | `SELECT o.*, m.role FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.cohort_id=? AND o.horizon_days=?` | 全库 +24,516 行（+11.2%）；matured 29,162 vs 24,979；revised 13,197 vs 12,234；最坏 cohort 单 horizon 9,268→11,796 |
| F-106 重复计数 | `forward.py:484-485` + `:497-506` | members 无 DISTINCT，counts 按 member 行累加 | run_stage 2,245/8,980 vs 实际 2,109/8,436（+544）；_series 多查 6,129 次 |
| F-107 matured 非终值 | `forward.py:145-149`、`:60, :201`、`:545-546`、`:547-554` | 只有 4 个判断字段变化才留痕 | 1,722 条 matured 被改值（6.9%），最大 −1.0039pp；revisions.last_computed_at 给错时刻 |
| F-108 时间语义混用 | `forward.py:148-149` / `:145-146` / `:550-554` | 三处都叫 computed / last_computed | 197,394 行 last>computed；167,319 行 end_date 已漂移；无法回答"重算几次" |
| F-109 无输入指纹 | `forward.py:233-246`、`:495`、`:334-339` | inputs_version=publication_id/run_id | 无法证明两次 evaluate 同输入；12-11T22:00 那轮连 run 行都没有（`cli.py:1866` 不建 run），却改了 1,722 条值 |

补充事实：`daily.py:1092-1102` 同日对同一 cohort 先 `cohort_freeze` 再 `due_only_refresh` 两次求值；12-12 13:03:57 与 22:59:18 两个 cohort 的 freeze_json.code_version 都写 `1.0.27`，而 1.0.28 是 12-12 23:48–12-13 07:32 之间上线的（备份 config/app.yaml 佐证）。

## 9. 修复方向（给 lead，未实施）

1. **F-105**：`forward.py:566-569` 改为按 role 分三次聚合，或先 `SELECT DISTINCT cohort_id,fcode,role FROM forward_member`（formal 无重复，control 侧用 `MIN(matched_to)` 收敛到 1 行/role）；status_counts 必须来自 observation 单表，不得来自 JOIN 结果。
2. **F-106**：`forward.py:484-485` 加 `SELECT DISTINCT fcode, role`，或先按 fcode 去重建索引再跑 horizon 循环；counts 只在 `_write_observation` 首次插入/变更时计。
3. **F-107/108**：`revisions.last_computed_at` 改为 `MAX(observation.last_computed_at)`（或加 `last_attempt_at` 列），summary 输出加 `matured_value_changed_rows`；前端在 matured 旁标"可被重算"。
4. **F-109**：按 §6 加列 + 唯一索引，写入点在 `forward.py:134-163 / :233-246`；`cli.py:1866` 补 `start_run`，否则 22:00 那类写入永远无 run 可追溯。

## 10. 局限

- 只读快照，数字随库每日变化；文中所有值都带采样时间，复现脚本可重跑。
- 行号来自本地 checkout HEAD `5d86614`，镜像 1.0.28 内 forward.py 未 diff（unverified）。
- "computed_at 变但经济值未变"为结构性不可观测，0 行不等于生产未发生。
- 无历史 n_obs 快照：漂移结论由 end_date 与 computed_at 的日期比较 + last_computed_at 推出，未还原逐次窗口。
- `/api/v1/strategy/evidence` 的 `forward_cohorts=12` 与库内 26 的口径差未定位到具体 SQL（unverified）。
- 未执行任何写操作、migration、容器重建；未验证修复后行为。
