# Stage 6.5 审计报告（生产故障恢复 · 净值日期证据 · 多源融合实质验证）

- 本轮任务来源：用户 m11498（2026-12-09 23:52 +08:00），19 节，含 22 问与 8 项判定
- 本轮取证窗口：2026-12-09 23:52 → 2026-12-10 09:00（+08:00，逐处标注实际时刻）
- 仓库：`C:/Users/nick/Documents/fund/fund`（工作树，150+ 文件未提交，按纪律不提交）
- 最终候选镜像：`fundana:1.0.2.2-rc34` / image id `sha256:f1cb8da62d5c3ddbe743c3efef6bcd091920bf8864c46260c5e3feda8523760c`（133 个 `fundana/**/*.py` + `deploy/docker/scheduler.py` + `tests/test_batch_e.py` 与工作树 sha256 全等）
- 生产：`fundana:1.0.2`（rc13 `sha256:83446bf28205a9e4b3b049285a529dded083e3cc810eecaed0ebf967be041821`）、schema 0050、generation 96、nav=metric 2026-12-08
- **本轮生产变更数量：0**（未迁移、未切镜像、未改配置、未写库、未停 scheduler）；生产侧只发生**调度器自然写入**（见 §2.2）

> 三态约定（沿用 m11498 §四）：`代码实现` = 工作树/候选镜像里的代码；`隔离验证` = 在副本卷/容器内跑出的证据；`生产生效` = 生产容器实际运行的行为。三者不一致处逐项标注，不合并叙述。

---

## 1. 生产基线（2026-12-10 08:02:24 只读复核）

| 项 | 事实 | 备注 |
| --- | --- | --- |
| 镜像 | api / scheduler 均 rc13 `83446bf2…` | Up 24h+，RestartCount 0 |
| schema | `0050_publication_recovery.sql` | 75 表；0051–0055 未迁移 |
| generation / publication_id | 96 / `25b882d696c04f74851e5d525a0e75fa` | run `20261209T073753-screen-a6bbca` |
| nav_as_of = metric_as_of | 2026-12-08 | 攻击轮之后未推进 |
| 应披露池 / 覆盖 | 8,228 / 7,502 = 91.18% | 12-09 07:30 轮 |
| 净值行数 | 12-04 8,259 / 12-07 7,765 / 12-08 7,781 / 12-09 7,815 | 12-09 已采集但未成为有效日 |
| 当前指标（fund_metric） | 220,554 行 / 8,394 只；end_date 12-04 74,331、11-03 67,167、11-19 67,095 | 已被事故轮改写，见 §3.2 |
| 指标日表 | as_of 12-08 24,264 / 12-07 24,348 / 12-04 25,179 | 12-08 仍完好 |
| publication_attempt | 9 行，第 9 条 failed（stage=publish） | 见 §2.1 |
| 未解决缺口 | 2,096（historical 1,486 / missing 471 / never 139） | `nav_gap_queue` 无 `gap_state` 列（0051 未迁移） |

**口径提醒**：`nav_gap_queue` 的 not_due / not_expected 分类来自隔离副本（已迁移 0051），生产上不存在这些列；引用时须注明"隔离口径"。

---

## 2. 自然调度窗口（12-09 21:30 与 12-10 07:30）

### 2.1 2026-12-09 21:30 —— FAILED（不是 PENDING）

| 项 | 事实 |
| --- | --- |
| run_id | `20261209T213002-daily-c27253` |
| trigger / force | auto / False（notes = `publish_exception`） |
| 起止 | 21:30:02 → 21:39:54，592 s |
| 净值写入 | 7,710 行（nav_date 2026-12-09） |
| 覆盖率 | 7,710 / 8,742 = 88.19% < 90% |
| 有效日选择 | **回退到 2026-12-04**（94.47%，eligible 分母） |
| run_context | `7758a0fad469ae2cc735d9c8528724a0`（business 12-09 / nav=metric 12-04 / universe 8,742 / covered 8,259 / 94.47% / screening 7,710 / unknown_lifecycle 322） |
| screen_run | `20261209T213912-screen-4f437f`（status done，未发布） |
| publication_attempt#9 | `publication_older_than_current: new run … nav_as_of=2026-12-04 metric_as_of=2026-12-04 < current … nav_as_of=2026-12-08` |
| publication | **未变**（仍 gen96） |
| daily_lock | acquired 21:30:00 / heartbeat 21:39:24 / released 21:39:54 / fence 3（正常释放） |

### 2.2 2026-12-10 07:30 —— SKIPPED（窗口迟到 30 分钟，属 catch-up）

| 项 | 事实 |
| --- | --- |
| 07:30 是否执行 | **否**。宿主/Docker 未运行（Docker Desktop 随用户登录，F-21）；scheduler 08:00:31 重启后日志 `触发 07:30 窗口（现在 08:00）` |
| run_id | `20261210T080034-daily-68287f`，08:00:34 → 08:05:02（268 s） |
| trigger / force | auto / False（catch-up 仍走同一路径） |
| 结果 | `skipped`，reason `no_new_effective_date` |
| 关键字段 | nav_date 12-09 / **as_of 12-04** / prev_max 12-09 / prev_effective 12-04 / metric_current_pct 99.36 / universe 8,742 / coverage 95.08（12-04 全量分母） |
| 业务解释 | 12-09 覆盖率 7,815/8,742 = 89.40% < 90%（rc13 全量分母）→ 回退 12-04；12-04 ≤ prev_effective → 判"无新有效日"跳过 |
| 副作用 | 新 run_context `8a9db5ddc6b2d9606d0b049934c16bee`；未重算指标、未建 screen_run、无新 attempt、publication 未变 |

**性质**：12-10 07:30 与 12-09 21:30 **同根因**（F-37 分母口径 + 日期回退），区别只是前者被 controlled_skip 拦住（不报错）、后者走到发布被拒（failed）。**生产自 12-08 之后没有产生新的有效净值日**，这已经是"长期无新成功后发布"的活标本 —— 也正是 m11498 §十一建议加告警的场景。

### 2.3 验收影响

- 已发生窗口 3 个：12-09 07:30 通过 / 12-09 21:30 failed / 12-10 07:30 skipped。
- **连续合格交易日 = 0**（12-09 当天就因 21:30 失败而不合格）。
- 原 G1（连续三个真实交易日）判定 **FAILED**，不再标 PENDING；失败窗口永久保留，不改写为 PASS。

---

## 3. 事故重放与副作用（P0）

### 3.1 真实事故重放（真实响应，非合成）

- 证据：生产 `raw_object` 里的 21:30 B1 原始响应，sha `781511dbf51ba98b97fdfdd79dfd9b2295888f5f9a1117c00784a1f295d89c07`，4,769,290 B，抓取于 2026-12-09T21:30:13+08:00；解压导出为 `stage65/evidence/incident_b1_20261209T2130.html`。
- 基座：`backups/20261209T073914-daily/fundana.db`（12-09 07:39 状态包，gen96），复制成隔离卷，先迁移 0050→0055。
- 结果（`stage65/replay_2130b_result.json`）：

| 指标 | 生产 rc13 事故轮 | rc32 重放 |
| --- | --- | --- |
| 写入行数 | 7,710 | 7,708（差 2 = laggard 过滤边界，同一响应） |
| 批次判定 | — | normal / labels_match_values |
| 行级证据 | — | change 5,371 / flat_unproven 2,328 / unproven_no_reference 9 |
| unproven_ratio | — | **0.3032** |
| 12-09 全量分母 | 88.19% | 88.17% |
| 12-09 eligible 分母 | — | **92.01%（7,708 / 8,377）** |
| 选中的有效净值日 | **2026-12-04** | **2026-12-09** |
| 历史指标是否被改写 | 是（12-04 basis 4,356 → 74,331） | 否（2026-12-04 4,356 / 2026-12-08 67,473 保持） |

- 结论：**事故根因有两层** —— ① 有效日选日的分母口径（eligible vs 应披露全量），② 缺少"候选日不得早于已发布日"的单调保护。前者在 Stage 6.4 已修（重放里旧口径也已选 12-09），后者是本轮新增（F-37）。两者叠加后，同一响应不会再退回 12-04。

### 3.2 25,179 条的副作用：查实，不是"仅 computed_at 变化"

以 07:39 备份（事故前）与生产活库（事故后）对比（`stage65/metric_side_effects_result.json`）：

| 项 | 事故前 | 事故后 |
| --- | --- | --- |
| fund_metric 中 end_date = 2026-12-04 | 4,356 | **74,331** |
| 仅事故后存在的键 | — | 69,975 |
| 共同键中业务数值变化 | — | **3,041** |
| 共同键中仅身份/时间字段变化 | — | 1,315 |
| 列级变动 Top | — | undefined_reasons_json 2,425 / start_date 2,343 / n_obs 2,343 / years 2,346 / annual_dec 1,230 / sharpe 1,122 / nav_sig 117 |
| computed_at 范围 | — | 2026-12-09T21:36:09 … 21:38:00（112 个不同值） |
| fund_metric_daily as_of=2026-12-08 | 24,264 | 24,264（**未被覆盖**） |

补充事实：
- 主键是 `(fcode, period_days, formula_contract)`，**没有 as_of 列** → 12-08 的当前指标被 12-04 的重算原地覆盖；事故后 `fund_metric` 里 12-08 当前行从 67,518 降到 9，等于"当前指标集整体退回一天"。
- 新增 2,502 行来自 12-09 新带净值基金（fund 数 8,116 → 8,394）。
- `fund_metric_snapshot`（季度，最新 as_of 2026-09-30，24,054 行）未受影响。
- 读取方：`/api/v1/funds/{code}` 返回的指标区读 `fund_metric` 当前表 → 事故后返回 12-04 basis（样本 000003 各周期 end_date 为 2026-11-03 / 11-19 / 12-04）；`fund_metric_daily` 只在研究/PIT 路径读。
- **结论**：`publication 指针没变` ≠ `库没变`。这正是 m11498 §十六⑥ 要求的区分，也是 F-44 的存在理由：任何重算必须先归档旧值再写新值。

---

## 4. 代码修复（三态：均已实现 + 隔离验证，未生产生效）

| 缺陷 | 代码位置 | 关键行为 | 隔离证据 | 生产生效 |
| --- | --- | --- | --- | --- |
| F-37 有效日回退 | `fundana/universe.py::_effective(not_before=)`、`runcontext.py::build(not_before=)`、`daily.py`（读 `latest_published` 的 nav_as_of，显式 business_date 豁免，兜底断言 `candidate_before_published`） | 候选日早于已发布日直接不进指标/筛选/发布 | §3.1 重放选 12-09 且历史指标零改写 | ✗ |
| F-39 行级日期证据 | 迁移 `0053_nav_date_evidence.sql`；`collect.row_date_evidence`；`universe._evidence_block`；gate `date_evidence`（warn>0.25 / block>0.85） | 五级证据 change / prev_pair / flat_unproven / unproven_no_reference / legacy；平盘行写库但标 `flat_unproven`；`showday[0] > business_date` → `future_label` 拒写 | 重放 unproven_ratio 0.3032，未触发阻断 | ✗ |
| F-42 采集/发布资格分离 | `daily.pending_disclosure_decision` + `PENDING_DISCLOSURE_FLOOR=0.5`；`cli.py` 接受 `deferred_pending_disclosure` | 数据没到就 `deferred_pending_disclosure`（skipped，保留当前 publication），数据健康但覆盖不足才 failed | tests/test_stage65 6 项 + 重放 `no_deferral_needed` | ✗ |
| F-44 指标失效 | 迁移 `0054_metric_invalidation.sql`；`fundana/metrics/consistency.py`；daily `metric_consistency` 阶段；gate `metric_input_integrity` | 归档到 `fund_metric_invalid` → 重算 → 算不出就保持不存在；不按 fcode 删历史 | §7 DJ 撤源与 TX 撤源实测 | ✗ |
| F-31 中债指数 POST 缺陷 | `fundana/fetch/http.py::post_form`（rc13 缺 `raw_origin/raw_replaces` 形参） | rc13 每个 200 的 POST 抛 `name 'raw_origin' is not defined` | 生产 index 阶段恒 ok=false；候选已修（`PostFormOriginTest` 3 项） | ✗ |
| F-10 raw 溯源 | `audit/raw_evidence.py`（既有）+ 本轮只读核查 | 新增采集校验文件存在 / sha 匹配 / fetch_event；历史缺失单列 | §8 | 部分（只查行） |

阈值标定说明（不是"降门槛"）：`date_evidence` 的 block 线取 0.85，是因为**真实晚间窗口的 unproven_ratio 就是 0.3032**（债基多日不动是常态）；若按 0.25 硬阻断，等于每天晚间都发不出去，与"真实数据达标时必须能正常发布"直接冲突。0.25 只作为告警线。

---

## 5. F-10 raw 溯源现状（历史缺失与新增防护分开）

| 项 | 数值 | 分母/单位 |
| --- | --- | --- |
| raw 目录文件数 | 910 | 文件 |
| `raw_object` 行数 | 91,973 | 行 |
| 净值引用的不同 SHA | 8,738 | SHA（去重） |
| 找不到文件的 SHA | 8,051 | 占 8,738 的 **92.14%** |
| 本轮 DJ 融合 | inserted 508、raw_missing **0** | 行 |
| 本轮 TX 容灾 | raw_missing **0** | 行 |
| DJ 卷文件级校验 | `raw_files_on_disk = 0`（该卷只恢复 DB，未恢复 raw 目录） | 只能给"DB 级溯源通过" |

结论：`provenance_integrity` 只查 `raw_object` 行是否存在，**不校验文件与内容哈希** → 不能称"原始证据完整"。历史缺失（92.14%）不可回收，本轮不要求全恢复，但新增采集必须满足"文件存在 + sha 匹配 + fetch_event + parser_version"。

---
