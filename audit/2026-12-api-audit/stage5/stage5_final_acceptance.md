# 第五阶段最终验收（stage5_final_acceptance）

> 生成时间：2026-12-09 09:02 CST；Stage 6.2 复核更新 14:10 CST  
> 生产镜像：fundana:1.0.2 = sha256:83446bf28205a9e4b3b049285a529dded083e3cc810eecaed0ebf967be041821（LABEL 1.0.2-rc13 / stage51-rc13），api 与 scheduler 同 ID，RestartCount 0  
> schema：0050（0050_publication_recovery.sql）  
> 判定规则来源：m07338 §一.4（连续三个真实交易日的八条标准）
>
> **两条口径校正（Stage 6.1，m07700 §二）**
> 1. 2026-12-08 23:01:38 的补跑跑在 **rc11**（心跳停摆修复是 23:39 的 rc12 才进镜像），不能作为 rc13 的调度/心跳证据，也不计入自然窗口。
> 2. 截至 2026-12-09 09:02 只有 **07:30 一个自然窗口**，等于"一个交易日的一半"，不得表述为"一个完整交易日已通过"。

---

## 1. 判定结论（当前）

**第五阶段尚未正式结束** —— 截至 2026-12-09 21:40，6 个待记窗口中已发生 **2 个**：12-09 07:30 **通过**、12-09 21:30 **失败**（`publish_exception` / `publication_older_than_current`，见 §4.1）；其余 4 个（12-10 07:30/21:30、12-11 07:30/21:30）未发生。

| 判定 | 说明 |
|---|---|
| 当前状态 | **进行中（尝试 2 / 通过 1 / 失败 1 → 1/6 通过；按交易日算 0/3 —— 12-09 早间通过、晚间失败，该交易日不通过）** |
| 已完成 | 2026-12-09 07:30 自然窗口：auto、无 force、success、gen96 |
| 已失败 | 2026-12-09 21:30：run `20261209T213002-daily-c27253`，failed，592s，nav_as_of 回退 12-04 → 发布被拒（F-37 生产暴露，见 §4.1） |
| PENDING | 2026-12-10 07:30/21:30、2026-12-11 07:30/21:30（4 个） |
| 预计可判定时点 | 2026-12-11 21:30 窗口结束后（若三日内无新阻断） |
| 阻断项 | 验收本身无阻断；但 Stage 6.3 发现 F-38（跨源日期对齐误判，阻断 1.0.2.1 发布路径），与第五阶段验收并行处理 |
## 附：Stage 6.3 复核（2026-12-09 17:10）

- 窗口进度：**尝试 2 / 通过 1 / 失败 1 → 1/6 通过**，交易日口径 **0/3**；12-10/12-11 共 4 个窗口仍 PENDING。
- 生产仍 rc13 / schema 0050 / gen96 25b882d6… / nav=metric 2026-12-08 / 池 8,228 / 覆盖 7,502 = 91.18%。
- 本轮未部署、未迁移、未写生产库；所有验证在隔离卷。
- 新缺陷：F-37（有效净值日分母，已修未部署）、F-38（日期对齐误判，OPEN，阻断 1.0.2.1 上线）。
- 结论：**第五阶段仍未正式结束**，不得因 Stage 6.3 的代码进展而提前关闭。

---

## 2. 八条验收标准逐条状态

| # | 标准（m07338 §一.4） | 状态 | 证据 |
|---|---|---|---|
| 1 | 自动调度正常 | **部分通过**（1/3 交易日） | 12-09 07:30 由调度器触发，trigger=auto、force=False、554.1s success；心跳 next_run 21:30 |
| 2 | 有效净值日能够合理前进 | **待观察** | 12-09 窗口 nav_as_of 仍为 12-08（12-09 净值收盘后才披露，属正常）；需看 12-10 是否前进到 12-09 |
| 3 | 正常发布能力得到验证 | **通过（单轮）** | 12-09 07:38 gen96 committed，verify --db ok=true，指针/state/revision 三方一致 |
| 4 | 不需要人工 force 才能恢复 | **通过（单轮）** | 12-09 窗口 force=False；12-08 23:01 补跑亦 force=False |
| 5 | 门禁读取本轮真实证据 | **通过** | 批次 daily-b03e4513f241c4ae（17,061 行）run 归属本轮；validation_context + validation_batch 两条 check 均读本 context b1799ce0… |
| 6 | 无新增核心 P0/P1 阻断问题 | **通过** | 09:00 巡检无新增；F-30 为 P2 观察项 |
| 7 | 自动备份能够正常完成 | **通过（单轮）** | 20261209T073914-daily 7,768,282,718B，1,077s，DB gen96、reports↔DB 一致、verify ok |
| 8 | 发布数据库与产物一致 | **通过** | verify --db ok；指针 = runs/20261209T073753-screen-a6bbca/revisions/25b882d6…；state gen96 同路径 |

---

## 3. 已完成窗口详情（2026-12-09 07:30）

| 字段 | 值 |
|---|---|
| trigger / run_id / status | auto / 20261209T073001-daily-bf3406 / success（07:30:01→07:38:29，554.1s） |
| notes | types=bond force=False trigger=auto |
| 目标日期 / 有效净值日 | business_date 2026-12-09 / nav_as_of = metric_as_of **2026-12-08** |
| 三池 | screening 7,502（100%）/ monitor 9,215（84.4%）/ unknown_lifecycle 99 / pending 1 / stale 28 |
| 池覆盖 | universe 8,228 / covered **7,502 = 91.18%**（较上轮 +15 只、+0.19pp） |
| 新基金 | 30 天窗口 629 只，带净值 287（45.63%） |
| 筛选与发布 | universe 8,206 / base_pass 3,077 / formal 105 / published 56 / locked 7 / watch 63 / rookie 30 / core 38 / core10 10；8 榜（stable 56、enhanced 0、core 38、core10 10、long 0、watch 63、locked 7、rookie 30） |
| validation_batch | daily-b03e4513f241c4ae（17,061 行）+ cross_sample-7f73a4c37acdc970（1,419 行） |
| 日期分类 | same_day 8,275 / suspected 28 / undetermined 54 / missing 345 / stale 1；soft 0、mismatch 0；**date_issue 83 = 0.95%** |
| 门禁 | status warning、blocks 空；warnings 6（enhanced_empty、forward_not_ready、valuation_unavailable、stale_publication、board_drift、dsr_skill） |
| 缺口 | 未解决 2,096（1,486/471/139）；本轮新增 13、回补 15、gave_up 0；应披露未取当日净值 **726 只** |
| 备份 | 20261209T073914-daily 7,768,282,718B / 1,077s / gen96 / verify ok |
| 心跳与锁 | 心跳持续推进至 07:38:03；锁 fence 2、07:39:14 释放；database is locked 0 次；每窗口仅 1 次 daily start |

---

## 4. PENDING 窗口（不得以模拟数据填充）

| 窗口 | 状态 | 备注 |
|---|---|---|
| 2026-12-09 21:30 | **FAILED** | run `20261209T213002-daily-c27253`，`publish_exception`，592s，trigger=auto；详见 §4.1 |
| 2026-12-10 07:30 / 21:30 | PENDING | 未发生 |
| 2026-12-11 07:30 / 21:30 | PENDING | 未发生 |

### 4.1 2026-12-09 21:30 窗口失败（F-37 生产首次暴露）

| 项 | 值 |
| --- | --- |
| run | `20261209T213002-daily-c27253`，**failed**，notes `publish_exception`，21:30:02→21:39:54（592s），trigger=auto，force=False |
| snapshot | 写 7,710 行 nav_date=2026-12-09（rc13 无 F-39 守卫） |
| run_context | `7758a0fad469ae2cc735d9c8528724a0`，**nav_as_of = metric_as_of = 2026-12-04**，universe 8,742 / covered 8,259 = 94.47%，screening 7,710 |
| validation_batch | `daily-e17592600f653e14` 17,077 行（same_day 8,257 / suspected 59 / missing 329 / undetermined 58） |
| 门禁 | precheck ok=true，warnings `formal_board_empty[bond_enhanced]`（合法空榜） |
| 发布 | **拒绝**：`publication_older_than_current`（12-04 < 当前 gen96 的 12-08）；gen96 未变 |
| 锁/心跳 | fence 3，heartbeat 21:39:24，released 21:39:54；无 `database is locked`；窗口内 1 次 daily start |

**根因**：rc13 无 F-37 的 eligible 分母修正 → 12-09 覆盖 7,710/8,742 = 88.19% < 90% → 回退到最近 ≥90% 的 12-04（94.47%）→ 发布守卫按设计拒绝更旧发布。属**已知缺陷的生产暴露**，不是新缺陷。

**数据未被污染**（只读核查 21:42）：7,710 行按快照自身 prev 字段分类 = 已披露 12-09 且 prev=12-08 **6,678** / 12-09 与 12-08 同值且 prev=12-08 **1,059**（真实平盘）/ 无 cur 38 / 异常 2；TX-03 对两组各 20 只在 21:42 全无 12-09，不能裁判。

**副作用**：`fund_metric_daily` 12-04 行被重写 25,179 条（21:30:20–21:38:00）；新增一套基于 12-04 的 screen_run/screen_pick（未发布）；publication/指针/state 未变。

**修复选项（未执行）**：A 部署 rc30（含 F-37 修正，需 0052 迁移+维护窗口）；B 数据侧把 12-09 覆盖补到 ≥90%（需 +158 只）；C 观察 12-10 07:30 隔夜披露是否自然越 90%。

**12-08 23:01 的补跑不计入自然调度验收**（m07338 明文要求）：它是 catch-up，只能证明「自动触发链路通、无 force 能发布」。

---

## 5. 剩余非阻断问题（不影响继续验收，但需记录）

| 编号 | 级别 | 问题 | 当前处置 |
|---|---|---|---|
| F-30 | P2 | 同一有效净值日被发布两次（gen95/gen96 均 nav 12-08），门禁只报 stale_publication warning；根因是 controlled_skip 决策口径（采集前快照 88.77%）与发布口径（采集后 91.18%）不同源 | **Stage 6.2 已修（代码+隔离验证，生产未生效）**：采集后按 `publish.signature` 输入指纹判定，无实质变化即 `publish_skip/no_material_change`；真实 0050 副本 daily4 实测未新增发布。生产 rc13 仍是旧判定 |
| F-29 | P2 | 备份对每个文件重复计算 sha256，7.7GB 备份耗时 18–22 分钟 | 暂缓（用户 §二.6） |
| F-21 | DEFERRED | Docker Desktop 引擎随用户登录启动，真正无人值守需 Windows 服务/WSL2 systemd | 暂缓（用户 §二.7） |
| — | P2 | 缺口队列饥饿：take_gaps 按 priority 排序，historical_gap(20) 被 missing_on_as_of(1/5) 与 never_nav(50) 挤掉，1,486 行 attempts 全 0 | **Stage 6.2 已修（迁移 0051 + `plan_gaps` 配额 50/30/20，隔离验证）**：生产副本上旧口径 top200 = missing 200 / historical 0 / never 0；新口径 6 轮消费 215 条 = historical 110 / missing 57 / never 48。生产未迁移 |
| — | P2 | historical_gap 中 **99.06%（1,472/1,486）疑似披露频率伪缺口**：这些基金相邻净值间隔中位数 7 天，非披露日被当缺口 | **Stage 6.2 已落 0051 披露日历**：生产副本重分类 2,087 条 → not_expected 1,362（其中 weekly+not_expected 1,349）/ not_due 510 / due 215。注意这是「疑似」口径，官方披露规则未取得，不能据此删除缺口行 |
| — | 说明 | 覆盖率四口径已实现（`exact_date_coverage` / `expected_disclosure_coverage` / `usable_nav_coverage` / `overdue_disclosure_rate`），**不得用宽限窗口内的可用率替代生产覆盖率** | 生产 `health/daily` 仍只报 exact-date 口径；四口径只在影子与 `/api/v1/universe/coverage` 的 `disclosure` 块（未部署） |
| — | 不可验证 | 完整历史 PIT：fund_metric_snapshot 无真实历史，只有 recomputed | 用户 §二.8 暂缓；pit_provenance 已能标注 |

---

## 6. 正式结束第五阶段的依据（待 12-11 后填写）

结束时需补齐以下证据，缺一不可：

1. 12-10（两窗口）、12-11（两窗口）全部 trigger=auto、force=False 的实际 run 记录；12-09 21:30 已发生且失败（§4.1），修复前该日不通过；
2. 至少一次 nav_as_of **向前推进**（12-09 → 12-10 或更新），证明采集链路能拿到新披露；
3. 每轮 validation_batch 的 run 归属、日期异常率、缺口增减；
4. 每轮 publication / context_id / revision / pointer / state 五方一致性（verify --db）；
5. 每轮自动备份与心跳记录（含长任务期间无 503）；
6. 无新增 P0/P1；若出现 controlled_skip，必须能给出业务原因（无新披露 / 有效净值日未前进），不能是故障导致。

---

## 7. 与 Stage 5.1 报告的关系

| 文档 | 关系 |
|---|---|
| stage5_final_readiness.md | Stage 5.1 上线前判定（GO 已执行）；本文是其**上线后**的自然调度验收 |
| stage5_deployment_report.md | 部署过程与 rc13 上线事实；本文不重复 |
| production_acceptance_log.md | 逐窗口原始台账；本文只做阶段性判定 |
| findings_closure_matrix.md | F-01…F-29 三态（代码实现/隔离验证/生产生效）；本文新增 F-30 观察项 |

**口径纪律**：本文所有数字来自生产只读查询与 /api/v1/health/daily，未使用估算；PENDING 窗口一律留空，不用「预计」「应该」填充。

---

## Stage 6.4 追加（2026-12-09 21:20，rc30）

**A 轨进度：尝试 2 / 通过 1 / 失败 1（1/6 通过）、0/3 真实交易日。** 已通过的唯一窗口仍是 2026-12-09 07:30（run `20261209T073001-daily-bf3406`，trigger=auto，554.1s，nav 12-08，池 8,228 / 覆盖 7,502 = 91.18%，gen96）。12-09 21:30 **已失败**（F-37 生产暴露，见 §4.1）；12-10/12-11 的四个窗口在本轮取证截止时仍未发生，记 PENDING。

### 本轮对 A 轨的输入（都是隔离结论，尚未进入生产）

| 结论 | 对 A 轨的含义 |
| --- | --- |
| F-39 守卫（三档 verdict + 行级过滤）在 19 项反例与三组真实 raw 回放中正确 | 生产当前 rc13 **没有**该守卫；12-09 21:30 若快照标签超前，生产仍可能写出幻影行 |
| F-42：部分披露窗口 date_issue 6.61% → `validation_date_alignment` 阻断 | 21:30 窗口在披露未完成时会失败；这是**门禁正确拒绝**，不是数据污染 |
| F-43：covered +2 只即判 `material_change` | 同日重跑可能多发一次 generation（榜单不变） |
| F-44：来源关闭后 `fund_metric` 残留 9 行 | 当前被池语义挡住，不影响 A 轨验收 |

### 三态提醒

F-39 / F-40 / F-41 / F-30 第一层 / F-37 全部是 **代码已修 + 隔离已验证 + 生产未生效**。在部署 rc30（或其后续）之前，A 轨观察到的任何窗口行为都只能用 rc13 的旧实现解释，不得引用新代码的行为作为生产证据。

### 验收口径不变

八条标准、六个窗口、三个交易日的口径不变；12-08 23:01 的补跑仍不计入。三个交易日全部通过后才可宣布第五阶段核心可靠性建设结束。
