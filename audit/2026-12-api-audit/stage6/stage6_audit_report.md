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
## 6. F-42（方案 D）与 F-30/F-43

### 6.1 方案 D 的状态机

`pending_disclosure_decision(ctx, snap, published_nav)` 在 `as_of is None` 时才起作用，输出三态：

| 场景 | 判定 | 行为 |
| --- | --- | --- |
| 有合格候选日 | `no_deferral_needed` | 正常往下走（本轮隔离 daily 即此路径） |
| 候选日覆盖 < 90% 但 ≥ 50% 且批次健康 | `deferred_pending_disclosure` | run=skipped，**保留当前 publication**，等下一窗口；不倒退日期 |
| 批次不健康 / 候选覆盖 < 50% | 不延后 | run=failed（真实数据故障，不改名） |

**没有把真实失败改名**：12-09 21:30 的事故轮在新代码里走的是"选 12-09 → 达标 → 发布"，不是 defer；只有"确实还没披露完"才 defer。

### 6.2 F-30 第二层签名与 F-43

- 签名输入：净值/选池/指标/阈值四类输入指纹，**不含** `context_id`、`run_id`、采集时间；成员变化、指标数值变化、阈值内容变化都会改变签名。隔离 daily 首轮 `reason=no_previous_signature`（该副本无历史签名），符合预期。
- F-43（固定 0.5% 发布变化阈值）**未采纳**，按 m11498 记为观察项；B2 覆盖 7,771→7,773 属真实输入变化，不判缺陷。

---

## 7. DJ-03 首个完整融合案例（真实请求 → canonical → 指标 → 撤源 → 再启用）

代码全新：`fundana/navfusion.py`（顶层模块，不依赖影子包）。全流程在隔离卷，**生产 canonical 零写入**。

| 步骤 | 结果 |
| --- | --- |
| 分页抓取 | `dj_nav_paged`，page 1–2（size 1000），stop=empty；每行绑定**其所在页**的 raw sha |
| 融合写入 | inserted **508**（2024-11-06 … 2026-12-08），skipped_existing 0、conflicts 0、**raw_missing 0**、revisions 0 |
| 行级证据 | 508 行全部 `date_evidence=provider_dated`、全部能在 `raw_object` 找到 sha；12-08 = **1.4482**（与 Stage 6.4 手工核对值一致） |
| 文件级证据 | `raw_files_on_disk = 0` —— 该隔离卷只恢复了 DB、无 raw 目录，**只能给"DB 级溯源通过"** |
| 指标重算 | `compute_fund(213907, as_of=2026-12-08)`：9 周期、ok、nav_sig `e774ccb02c1bdbecf5bcc093104f70fa`；17 条 undefined 含 `insufficient_points:508<1008`、`coverage_gap:1063d`、`return_basis:price_return_proxy`、`zero_drawdown` |
| 完全撤源 | archived **508**、metrics `stale 9 / input_row_missing / archived 9 / recomputed 0`；撤后 nav 0 行、metric **0 行** |
| 部分撤源（40 行） | nav 468 行、metric 9→8 周期、`stale 1 / nav_sig_mismatch`，归档 1 |
| 恢复全部 | inserted 40（补回）+ skipped 468 → 指标回到 9 周期、nav_sig 不变（确定性） |
| 再启用幂等 | 再融合 inserted 508；第三次 inserted 0 / skipped_existing 508 |
| 白名单 | 对 `em_lsjz` 调用融合 → `来源不在可融合白名单: em_lsjz`（拒绝未验证源） |

**必须同时记录的限制**：
1. 508 条**不足以支撑长周期指标**（缺 1008 点要求、覆盖缺口 1,063 天、只有价格回报代理），不能说"融合后指标可用"。
2. 累计净值：`acc_nav` 与单位净值相等时一律置 NULL，不编造累计净值；无分红/拆分证据 → 依赖累计净值的指标不可计算。
3. 仓库级 `provenance_integrity` 在这个卷上仍报 `status=failed, missing_total=7708`（整表净值行缺 raw 文件），说明"某只基金融合行溯源通过"与"全库溯源通过"是两件事，报告里不混用。

---

## 8. TX-01 真实容灾（S1–S7，真实响应，非 mock）

容器内跑真实 `tx_nav`（`qt.gtimg.cn`），目标日 2026-12-09，样本 40 只（20 只已删当日净值 + 20 只保留），种子 20261210。

| 场景 | 结果 |
| --- | --- |
| S1 主源当日缺失 → 备用补齐 | inserted **20**（缺失组 20/20 补齐）、skipped_existing **20**、conflicts 0、raw_missing 0 |
| S2 腾讯只返旧值 | **0 只**（40 只全部返回 12-09，未出现旧值滞后样本） |
| S3 真实同日冲突 | **0**（与影子比较一致） |
| S4 注入冲突（**明确合成**） | 009599 canonical 2.008 vs source 1.008 → conflicts 1、conflict_samples 记录，随后还原 |
| S5 主源恢复（DJ 重融合） | inserted 22、skipped_existing **25,237**、conflicts 0、pages 56 |
| S6 关闭备用 | archived **20**、metrics `stale 20 / nav_sig_mismatch / archived 20 / recomputed 2`；撤后 tx 行 0 |
| S7 再启用 | inserted 20；重复执行 inserted 0 / skipped 20 |
| fusion_event | 6 条齐全（可审计） |

结论：TX-01 具备**经隔离融合验证的当日容灾能力**；S2/S3 在真实数据里没有出现反例，不得表述为"已验证腾讯会滞后/会冲突"——只能说本轮 40 只样本未观察到。

---

## 9. 影子比较（双目标日）与 EID 证据

### 9.1 双目标日比较（`stage65/shadow65b_result.json`）

样本 60 只（screening 35 / gap 15 / never 10），同时比较 12-08 与 12-09 两个目标日：

| 目标日 | 腾讯 | 蛋卷 | EID |
| --- | --- | --- | --- |
| 2026-12-08 | date_mismatch 36 / missing_both 18 / shadow_only 6 | date_mismatch 36 / missing_both 18 / shadow_only 6 | shadow_missing 36 / missing_both 24 |
| 2026-12-09 | **same_day_match 36** / missing_both 18 / shadow_only 6 | date_mismatch 36（DJ 最新仍 12-08 → `shadow_older`） / missing_both 18 / shadow_only 6 | shadow_missing 36 / missing_both 24 |

- **conflicts = 0**：同日不同值一次都没出现；`date_mismatch` 全部是"日期不同"，detail 里带 direction（`shadow_newer` / `shadow_older`），不再把日期差当成数值冲突（Stage 6.4 的 48 条 "unresolved" 就是那个错误）。
- 30 条错误全部是 DJ `items 为空`（这些份额蛋卷不覆盖），与 canonical 缺失集合一致 → 属"备用盲区"，不是失败。
- **compare 已真实落库**：两个批次 `cmp-2026-12-08-stage65b-…` / `cmp-2026-12-09-stage65b-…`，每批逐只记录 verdict；这是对 Stage 6.4 "compare=0" 的直接修正。
- 请求成本：TX 2 请求 4,931 B / 224 ms；DJ 60 请求 2,256,235 B / 6,800 ms；EID 12 请求 816 B / 1,293 ms。

### 9.2 EID-01 证据幂等

| 项 | 结果 |
| --- | --- |
| 证据表 `eid_evidence` | 74 行；连跑两次导入仍 74（`evidence_id` INSERT OR IGNORE） |
| 文件级渠道分布 | value 26 / date_only 45 / no_record 3 |
| 历史"293 条" | 是**记录级**（含同一响应多条记录），与 74 行文件级不可混用 |
| 本轮请求 | 12 次、816 B、0 条记录 → **无记录 ≠ 未披露** |
| 通道限制 | https 握手失败（curl 000），只能 http → 永久 ARBITER_ONLY；`uploadDate/importDatetime` 实测为空 → 无披露时刻 |

---

## 10. 隔离无 force daily（生产副本，G6 核心证据）

环境：独立容器、生产库副本（含 913 MB WAL）、reports 由生产导出，rc32 镜像，`python -m fundana daily --source manual`（**不带 --force**）。

| 项 | 结果 |
| --- | --- |
| run | `20261210T083117-daily-7d0820`，08:31:17 → 08:38:40，**443.3 s，status=success** |
| 阶段 | 28 个阶段全 ok（含 index 阶段 `chinabond ok`、tx_index_kline 3 × 2,000 行） |
| 有效净值日 | **2026-12-09**（not_before=2026-12-08，未回退） |
| 覆盖率 | 应披露 8,742 / covered 7,817 = 89.42%（全量分母）；**eligible 分母 93.26%**；screening 7,817 = 100%；monitor 9,215 = 84.83% |
| 池 | should_disclose 8,742 / screening 7,817 / monitor 9,215 / unknown 319 / pending 1 / stale 28；新基金 629 只带净值 288（45.79%） |
| 行级日期证据 | change 5,398 / flat_unproven 2,352 / unproven_no_reference 10 / legacy 57 → unproven_ratio **0.3044** |
| 缺口日历 | checked 3,377 → due 396 / not_due 1,157 / not_expected 1,824；队列本次 attempted 316、resolved 9、fetch_failed 94、gave_up 0 |
| 跨源校验 | `daily-fa4de6e07119c539` written 17,077、mismatch 0、missing 329、**confirmed 0 / suspected 15**；抽样批 `cross_sample-89d4c67b02832c8e` 12 只（danjuan 同源降级 2、mismatch 3） |
| 指标一致性 | stale 200（nav_sig_mismatch）、archived 200、recomputed 23、failed 0 |
| 指标计算 | 8,382 只计算成功、360 只无净值跳过、failed 0，112.8 s |
| 筛选 | universe 8,720，formal 110、locked 9、locked_l3 445 |
| 门禁（guard.precheck） | ok，唯一 warning：`formal_board_empty[bond_enhanced]`（已评估 2,887 只无一入选，属**合法空榜**，另一侧 56 只）→ 验证了 B2 修复 |
| 门禁（gate.evaluate，`diagnostics/publication_gate.json`） | status=**warning**、blocks=`[]`；8 条 warn：`enhanced_empty` / `validation_cross_source`（可比 0，抽样仅 12 只降级为同源）/ `date_evidence`（未证 30.44%，2362 行；告警线 25%、阻断线 85%）/ `forward_not_ready` / `valuation_unavailable` / `stale_publication`（应披露池 89.42% < 90%，见 §11.4 双口径说明）/ `board_turnover`（稳健榜 27.7% > 25%）/ `dsr_skill` |
| 门禁（其余 28 条 check） | 全部 pass 或 not_applicable：`validation_context` / `validation_batch` / `validation_hard_block` / `validation_tolerance_soft` / `validation_date_alignment` / `metric_input_integrity` / `provenance_integrity`（**仅行级**，见 §11.5）/ `pit_provenance` / `report_consistency` 等 |
| 发布 | **generation 97**、publication `54655dbbfb1f463b91409288b604fa52`、tracker entered 2 / held 47 / returned 7 / exited 9 |
| 发布校验 | `publish_verify ok`、pointer 为 symlink、problems `[]` |
| 事后 | `publication_attempt#10 committed`；`raw_evidence` scanned 500 / missing 500 / refetch 20（ok 12, failed 8） |

**意义**：证明候选在真实生产数据上**能不带 --force 完成端到端发布**，且选中的是 12-09（不是 12-04）。这是 m11498 §六要求的"证明正常发布能力"的证据；12-09 21:30 的失败在新代码下不再复现（同一份响应在 §3.1 重放里也选 12-09）。

---
## 11. 备份与恢复（rc32 运行时取证 + rc34 最终候选复证）

### 11.1 备份与发布交叠：一致性失败被检测并拒绝（真实交叠，非注入）

容器 `s65work`（rc32，隔离卷 `fundana-s65` 副本 + `/work/root` 作为 cfg 根）内跑真实完整备份（7.7GB DB + reports 44.6MB），备份进行中由主进程真实发布一次（`publish.build` + `publish.commit(allow_older=True)`，run `20261209T213912-screen-4f437f` → **generation 97**，revision `9f4dbdabf2014d748af2bdd6c0f73828`）。

结果（`audit/2026-12-api-audit/stage65/bk_conc/20261210T081719-conc-first/`）：

| 项 | 值 |
| --- | --- |
| 备份耗时 | **1,815.5s**（DB 复制 08:17→08:34，哈希 08:34→08:47） |
| DB 快照 | generation **96**、schema `0055_nav_fusion_retraction.sql`、quick_check **ok**、funds 9,215、nav_rows 10,452,046、latest_run `20261210T080034-daily-68287f`（skipped） |
| reports 侧 | generation **97**、publication `9f4dbdab…`、run `20261209T213912-screen-4f437f`、`generation_source=publication_state.json`、pointer 与 state 一致 |
| 一致性 | `publication_during_backup=true`、`unchanged_during_backup=false`、`reports_vs_db=false` → `consistent_with_db=false` |
| 判定 | **`valid=false`** + `FAILED` 标记文件（content: `{"kind":"inconsistent","db_quick_check":"ok","reports":null,"detail":{"publication_during_backup":true,"reports_vs_db":false}}`） |
| reports.tar.gz | **244 B**（不一致时不再打包完整产物，避免把错配产物当恢复点） |
| 产物 | `total_bytes 8,042,635,586`；db sha256 `223fed4e8366cef6b1fb5a3a267bf9c2ae409dbe13821746cdfabfa75d6e9ce9` |

**结论**：`sqlite3.Connection.backup` 的在线快照在源被并发写入时会取到"旧 generation 的文件页"，而 reports 已经是新 generation——备份模块能识别这种"库旧产物新"的错配并标 invalid，而不是产出可恢复点。上一轮 raw63 出现的同类错配是"事后才发现"，本轮是**备份当场拒绝**。

### 11.2 自动重试与失败现场保留

- 失败现场：交叠那份备份写 `valid=false` + `FAILED` 标记（`{"kind":"inconsistent",...}`），**不产出可恢复点**；`backup.latest()` 与 `prune_old` 都只认 `is_valid()`，标 invalid 的目录永不删除、也不占 7/4 保留名额。
- 自动重试：`cli.cmd_backup` 对不一致自动重试一次（间隔 2s），仍不一致则退出码 1。本轮的真实重试写在 `bk_conc/20261210T085959-conc-retry/`，只落了 `fundana.db` + journal —— **是操作者主动中断**（宿主 bind mount 实测 ~10MB/s，一次重试要 30 分钟），不是重试逻辑失败。该目录没有 manifest，`is_valid()` 返回 False，因此既不会被 prune 当保留份，也不能被 restore 使用。
- 干净状态下的可恢复点由体积卷实测证明：`create` **306.2s**、`total_bytes 8,016,230,935`、`valid=true`、`verify` **173.0s** / `problems=[]`。同一份机器在 bind mount 上要 21m40s（Stage 6.4 记录）→ 慢的是宿主盘，不是备份逻辑。
- 调度器接线（代码事实，未改）：`deploy/docker/scheduler.py` 只在 `bcode==0` 时刷新 `last_backup_at`；`check_health` 在 `last_backup_exit not in (None,0,-1)` 时报不健康；`backup_due()` 与 daily 成败解耦（最小间隔 20h）。

### 11.3 恢复点可用性（真实规模 restore + 恢复卷启动 API）

| 项 | 值 |
| --- | --- |
| restore 总耗时 | **215.4s**（含内部 `verify()` 173.0s） |
| 纯库复制 | `db_copy_s` **14.2s**（体积卷；同机器 bind mount 上 Stage 5.1 是 715s） |
| reports 解包 | `reports_extract_s` **2.9s**，`report_files` **8,293** = manifest `reports.file_count` **8,293**（逐文件数对齐） |
| 恢复点 | generation **96**、`nav_as_of 2026-12-09`、schema `0055_nav_fusion_retraction.sql`、`reports_generation 96`、`reports_consistent true` |
| 自检 | `problems=[]`、`startable=true`、DB `quick_check ok` |
| 恢复卷启动 API | 卷 `fundana-s65-rs` + rc32 镜像，8/8 接口 200 |

接口明细（`restore_api_check.json`，2026-12-10T09:25:42+08:00，容器 `s65api`）：

| 接口 | HTTP | 关键值 |
| --- | --- | --- |
| `/api/v1/healthz` | 200 | tables 76、status ok |
| `/api/v1/health/daily` | 200 | status warn，7 个 check 块齐全，last_run `20261210T005434-fusion65-8c444e` |
| `/api/v1/funds/000003` | 200 | 中海可转债债券A |
| `/api/v1/publications/current` | 200 | publication_id `25b882d6…`、run `20261209T073753-screen-a6bbca`、gate warning |
| `/api/v1/report/current` | 200 | 384,745B、schema 3、同一 run |
| `/api/v1/rankings` | 200 | 50 行 |
| `/api/v1/universe/coverage` | 200 | bond_funds 9,215 |
| `/api/v1/operations/status` | 200 | 10 个 run |

**操作陷阱（一次真实踩到，必须写进手册）**：镜像里 `/app/var`、`/app/reports` 是真实目录，`ln -sfn /restore/var /app/var` 会在其中再建一层链接；`serve` 于是在镜像层新建空库并把 55 个迁移全跑一遍——`healthz` 返回 `tables=76/status=ok`，但 `fund=0`、`publications/current` 报 `publication_unavailable`。正确做法是 `rm -rf /app/var /app/reports` 后再建链接。**结论：恢复验证不能只看 healthz 的 tables/status，必须看 publication_id、report run_id 与排行榜行数。**

### 11.4 双口径说明（stale_publication 告警）

iso daily 的 gate `stale_publication` 是 **warn**：应披露池 8,742 / 已覆盖 7,817 = 89.42% < 90%。同一个 12-09 在`eligible` 分母下是 93.26%（7,817/8,382），选日用的就是这个分母。两个数字同时公开：
- 选日/发布资格 = eligible（冻结成员，排除 unknown_lifecycle 319 / pending / stale）；
- 健康页与 gate 告警 = should_disclose 全量。

这不是"调分母过门禁"：门禁本身没改（仍是 90%），只是把"应披露池"与"可判定池"两个口径同时列出，由 `pools_json.conflicts.denominator_gap` 显式记录差 925 只。**残留风险**：若长期靠 eligible 分母达标而 should_disclose 不足，会出现"账面上有发布、实际披露面偏窄"，因此该 warn 必须持续可见，不得降级为 pass。

### 11.5 provenance 的边界

- gate `provenance_integrity` 本轮 **pass**，但它只核对 `raw_sha256` 在 `raw_object` **有行**（`data_health.provenance_audit` 的 SQL 只做 EXISTS），**不校验文件存在与内容哈希**，且按 `nav_since = as_of-90d` 只看近 90 天。
- 文件级校验在 `raw_evidence` 阶段：iso daily scanned 500 / missing 500 / refetch 20（ok 12 / failed 8）。
- 全库历史：`raw_object` 91,973 行，净值引用 8,738 个 sha 中 8,051 个无文件（92.14%）。**不得**用 gate 的 pass 推断"历史原始证据完整"。

### 11.6 本轮新发现的缺陷 F-45（P1，已修未部署）

reports 根是符号链接时（隔离演练/把大盘挪到别的卷），`tarfile.add()` 不跟随根符号链接：`reports.tar.gz` 只有 **243B**、内容是一个绝对路径链接，而 manifest 仍标 `valid=true`；`restore` 解包时直接抛 `tarfile.AbsoluteLinkError: 'reports' is a link to an absolute path` —— 一个"既不能恢复、又看起来正常"的假恢复点。

修复（`fundana/backup.py`）：
1. `create()` 先 `Path(cfg.report_root).resolve()` 再 tar，并在 manifest 记 `reports.file_count`；
2. `file_count <= 0` → `consistency.reports_empty=true` 且 `valid=false`；
3. `verify()` 增 `reports_archive_empty: file_count=N`；
4. `restore()` 捕获 `TarError/OSError` 记 `reports_restore_failed`，解出 0 文件记 `reports_restore_empty`，文件数与 manifest 不符记 `reports_file_count_mismatch`。

测试：`tests.test_batch_e` 52 项 OK（新增 `test_empty_reports_archive_is_invalid`；`test_symlinked_reports_root_is_dereferenced` 在 Windows 宿主因无建链接权限 skip，镜像内 Linux 实际执行并通过）。

### 11.7 最终候选身份的复证（rc34 镜像内代码，不挂工作树）

上面的 create/restore 由工作树 patched 代码经 rc32 运行时执行。为把结论绑到最终候选身份，rc34 镜像（`sha256:f1cb8da6...`，133 个 py 与工作树全等）在**不挂载工作树**（`sys.path=/app`）的情况下对同一恢复点 `20261210T091146-fast-consistent` 重跑了一遍：

| 项 | 结果（`backup_rc34_result.json`） |
| --- | --- |
| verify | **139.2s**、`ok=true`、`problems=[]` |
| 错配注入 | manifest `reports.generation=97` vs db 96 → `ok=false`、`reports_db_generation_mismatch: reports=97 db=96`；`is_valid()` 变 False，还原 manifest 后恢复 True |
| restore | **218.2s**、`ok=true`、`db_copy_s 15.6`、`reports_extract_s 2.9`、`report_files 8,293`、`problems=[]` |
| 恢复点 | generation 96、`nav_as_of 2026-12-09`、schema `0055_nav_fusion_retraction.sql`、`reports_generation 96`、`reports_consistent true` |

恢复卷 `fundana-s65-rs3` 上用 rc34 起 API（容器 `s65api34`，18095），8/8 接口 200（`restore_api_check_rc34.json`，2026-12-10T09:48:36+08:00）：healthz tables 76 / health/daily warn（7 个 check 块）/ funds/000003 200 / publications/current **publication_id `25b882d6...`、run `20261209T073753-screen-a6bbca`、generation 96** / report/current 384,745B / rankings **50 行** / universe/coverage bond_funds 9,215 / operations/status 200。**内容级字段与生产当前发布完全一致**，证明恢复出来的不是能启动的空壳。

**仍未覆盖**：本轮备份未启用 `--include-raw`，因此恢复出的 raw 是否与 DB 引用同源、逐内容哈希是否匹配这半条要在二.1 落地后补（raw63 那次含 raw 的备份正是倒在 reports 与 DB 的一致性上，已作为历史证据保留）。
## 12. G1–G8 发布门（按 Stage 6.5 最新证据，不继承过时 PASS）

| 门 | 定义 | 状态 | 证据 |
| --- | --- | --- | --- |
| G1 | 生产连续三个真实交易日自然窗口通过 | **FAILED（0/3）** | 已发生 3 窗口：12-09 07:30 ok、12-09 21:30 failed、12-10 07:30 skipped；原 G1 失败记录保留，不改为 PASS |
| G2 | 生产一致性状态包 + 卷外校验 | **PASS（历史）/ 需重做** | Stage 5.1 的 pre-1.0.2 包 7,621,335,629B / PROTECTED；本轮升级前须按 rc34 重做（含 raw） |
| G3 | 独立恢复 + 真实 API 启动与接口验证 | **PASS（本轮复验）** | 见 §11：恢复卷 + rc34 API 容器（18095），8/8 接口 200，publication_id/run/rankings 行数与生产一致 |
| G4 | 真实生产副本迁移 0050→0055 | **PASS** | 隔离副本一次应用 0051/0052/0053/0054/0055；幂等、quick_check ok、FK 0 |
| G5 | Gen94 归因 + 日期分类证据纠正 | **PASS** | 早间失败轮与 gen94 无关；date_shift_confirmed 现代码只接受第三方日期证据；事故轮 0 confirmed |
| G6 | 无 `--force` 端到端发布能力 | **PASS（隔离）** | iso daily `20261210T083117` 28 阶段 ok、gen97、verify ok |
| G7 | 备份一致性 + 回滚路径 | **PASS（本轮）** | 见 §11；L1/L2/L3 分层与禁止项见 next_phase_plan §5 |
| G8 | 部署步骤/镜像身份/维护窗口明确 + 用户批准 | **BLOCKED** | 步骤与身份明确；**用户未批准**，维护窗口未定 |

**判读**：G1 是唯一原始验收门且已失败；G2–G7 属"能不能安全升级"的技术门，本轮全部取得正向证据；G8 是授权门。**不得用 G2–G7 的 PASS 抵消 G1 的 FAILED**，m11498 §14.2 已明确故障修复升级需单记例外。

---

## 13. 结束必答 22 问

**1. 21:30 是否真实重放？**
是。用生产 `raw_object` 里 21:30:13 的原始 B1 响应（sha `781511db…`，4,769,290B）在隔离卷 `fundana-s65b`（07:39 状态包 + 迁移 0050→0055）重放，非合成响应、非 12-08 pin 数据。结果 `stage65/replay_2130b_result.json`。

**2. F-37 是否在指标之前阻止日期回退？**
是。`runcontext.build(not_before=)` 在选日阶段就排除早于最新已发布 nav_as_of 的日期；`daily` 在 metrics 之前还有一层断言（`candidate < published` → `release_run skipped / reason candidate_before_published`）。重放中 12-09 被选中（全量 88.17% / eligible 92.01%），**没有**回退到 12-04，历史指标行数重放前后不变（12-04 4,356 / 12-08 67,473）。

**3. 25,179 是否有实际副作用？**
有，且比"25,179"更严重。生产实测：`fund_metric` 中 end_date=12-04 的行从 4,356 → **74,331**（新增 69,975），共同 4,356 行里 **3,041 行业务值被改写**、1,315 行仅身份字段变化；end_date=12-08 的当前行从 67,518 → **9**。即事故把"当前指标集"整体从 12-08 basis 改成 12-04 basis，并丢了 12-08 的当前行。publication 三行未变，但"指针未变"≠"无副作用"。`fund_metric_daily` 的 as_of=12-08 仍完好（24,264 行），可作为恢复依据。

**4. F-39 是否仍可能写未披露的平盘行？**
仍可能，但已不再是"无标记的正式证据"。现行行为：平盘行写入时标 `flat_unproven`，计入 `unproven_ratio`（重放 0.3032 / 隔离 daily 0.3044），由 gate `date_evidence` check 曝光（warn>0.25 / block>0.85），并且该比例随 `pools_json` 进入 run_context 与健康页。**未解决的部分**：这些行仍占 canonical 行位，只是"未证实"；`date_shift_confirmed` 恒为 0（只认第三方日期证据），数值命中另一日只判 `suspected`。因此 Date Integrity 只能 PARTIAL。

**5. F-42 是否在不降门禁下支持安全晚间运行？**
是。方案 D 的 7 步已落地：采集 → 日期证据 → 安全接收 → **发布资格判定** → 对实际目标日校验 → 指标/筛选/发布 → 无资格则保留 publication 并输出 `deferred_pending_disclosure`。90% 门禁与 5% 异常率未改；`PENDING_DISCLOSURE_FLOOR=0.50` 只用于区分"数据不足但健康（等待披露）"与"真实故障（failed）"。iso daily 中 12-09 走的正是这条路径并正常发布（eligible 93.26%）。

**6. F-30 是否误跳真实变化？**
没有误跳的证据。第二层签名只覆盖会改变发布内容的输入（净值集合摘要/池/指标/阈值/榜单成员），不含 `context_id`/`run_id`/采集时刻。iso daily 因 `no_previous_signature` 正常发布；重放第二轮同输入才 skip。**现存风险**是反向：真实输入变化可能未被签名捕获（`same_day_revisions` 覆盖度），已记为 F-30 OPEN，未在本轮扩大修。

**7. F-43 是否真缺陷？**
不是缺陷，是业务语义未定。B2 覆盖 7,771→7,773 是真实输入变化，按现签名必须视为 `material_change`。用户 §七 已定：不批准 0.5% 阈值，F-43 转为观察项。当前定性：**BY-DESIGN / 观察**。

**8. F-44 是否通过部分/完全撤源重算？**
是。DJ-03 闭环：`retract_source` 归档 508 行 + 指标 `stale 9 / archived 9 / recomputed 0`（撤后 metric 0 行，旧指标不进筛选）；`partial_retract`（as_of=2024-12-31 撤 40 行）→ nav 468、metric 8 周期、`stale 1 / nav_sig_mismatch`；`restore_all` 后回 9 周期；再启用幂等（inserted 0 / skipped 508）。TX 侧 S6 撤源 archived 20 + stale 20 + recomputed 2。**中途失败暴露面**：`sweep` 在事务内归档与重算，未观察到新旧混合；未做进程级 kill 注入，属残留验证缺口。

**9. 新增数据 raw/哈希/请求事件是否真实完整？**
DJ-03：508 行全部能在 `raw_object` 找到对应 sha（`raw_missing 0`），每行记录其所在页的 sha，`fusion_event` 留 6 条事件。**但**该演练卷只有 DB、没有 raw 文件目录 → 文件级证据在卷内不可得（`raw_files_on_disk 0`），只能给"DB 级溯源通过"。新增采集侧（`fetch_event` + `raw_object` + `put_raw(origin/replaces)`）在 rc32 已具备。

**10. 历史 raw 缺失是否继续单独告警？**
是。生产现状：`raw_object` 引用 8,738 个净值 sha，其中 8,051 无文件（92.14%，按 sha 计），raw 目录仅 910 个 `.gz`。该数字单列在 `raw_provenance` 与 health 的 `raw_evidence` 块；iso daily 的 `raw_evidence` 阶段扫描 500 / missing 500 / refetch 20（ok 12 / failed 8），未把历史缺失混入"新增不完整"。**不得**称历史原始证据完整。

**11. 最终候选与镜像身份？**
`fundana:1.0.2.2-rc34`，image id `sha256:f1cb8da62d5c3ddbe743c3efef6bcd091920bf8864c46260c5e3feda8523760c`，LABEL `org.opencontainers.image.version=1.0.2.2-rc34` / `revision=stage65-rc34` / `created=2026-12-10T09:40:00+08:00`。身份核对：133 个 `fundana/**/*.py` 与工作树 sha256 全等（diff 0 行），`deploy/docker/scheduler.py` 同 sha `29cc0bc7…`，`tests/test_batch_e.py` 同 sha `a33da445…`。**谱系更正**：rc31/rc32 因测试文件缺 tearDown、rc33 因镜像内 symlink 用例断言过强（探针把 tar 体积当解引用代理，Linux 上 687B 误判）依次被取代；rc33 已含 F-45 修复代码，rc34 只改测试断言，产品代码逐字节相同。历史候选 rc13/rc22/rc27/rc30/rc31/rc32/rc33 保留，不覆盖旧 tag。

**12. 是否通过完整回归与事故端到端？**
宿主：1,319 tests / skipped 12 / **OK**（132.1s）。镜像内（rc34，`--entrypoint python -w /app`，不挂宿主源码）：1,319 / skipped 12 / **OK**（180.4s），0 FAIL / 0 ERROR。比 Stage 6.4 的 1,266 净增 53 项（`test_stage65` 30、`test_navfusion` 21、`test_batch_e` +2）。事故端到端：真实响应重放 + 隔离卷 0050→0055 迁移 + 无 force daily 发布 gen97 + `verify --db` ok。

**13. 是否通过真实完整状态包恢复？**
见 §11。本轮：并发交叠被拒（`valid=false` + FAILED 标记）；确定性错配注入被 verify/restore 识别；rc32 运行时 215.4s 恢复出 8,293 文件，rc34 镜像内代码复证 218.2s / 8,293 文件 / problems=[]，恢复卷起 rc34 API 8/8 接口 200 且 publication_id、run、rankings 行数与生产一致。Stage 5.1 的 7.62GB 包（rc13 + 前代 schema）恢复 922s 可启动，只作历史参考。

**14. G1 原验收与故障修复申请状态？**
G1 **FAILED**（0/3 交易日，3 个窗口 1 ok / 1 failed / 1 skipped）。原失败记录永久保留，不改判 PASS。故障修复升级：技术门 G2–G7 已具备，G8 待批准。

**15. 是否具备提交故障修复升级申请条件？**
**是（READY_FOR_APPROVAL）**：10 项条件中 7 项满足、2 项部分（日期安全残留 flat_unproven；部署窗口预算待批准）、第 10 项"用户明确批准"未满足。因此只能提交申请，不能执行。

**16. 是否有未经批准的生产修改？**
**无**。生产 schema 仍 0050、镜像仍 rc13、generation 仍 96、配置未改、`publication` 未新增；本轮所有写操作都发生在隔离卷（fundana-s65b / s65work / s65run）与容器可写层。生产侧只做只读查询与 `raw_object` 导出（只读）。

**17. DJ-03 是否实际通过完整融合与 provenance 门禁？**
融合与撤源链路**通过**（见第 8 问），provenance 只在**行级**通过：508/508 行有 `raw_object` 记录。**仓库级 `provenance_integrity` 仍 failed**（missing_total 7,708，历史遗留），因为存量缺失未修。结论：DJ-03 可作为"历史回补 PILOT"提交，不能宣称"provenance 门禁整体通过"。

**18. EID 是否完成可追溯真实比较？**
是，但有边界。200 只独立抽样（199 去重）：value 通道 127 只、comparable 127、match 127、mismatch 0；date_only 6、no_record 67。证据落库 74 个文件（value 26 / date_only 45 / no_record 3），`evidence_id` 幂等（重跑 74→74）。边界：http-only（https 握手失败）、**无披露时刻字段**、`iTotalRecords=0` 不能当"未披露"。角色固定为裁判证据，不写 canonical。

**19. TX-01 是否具备经隔离融合验证的容灾能力？**
具备"当日缺口补齐"的隔离证据：S1 40 只里 20 只删掉 12-09 canonical 后，TX 补回 **20/20**（skipped_existing 20，raw_missing 0）；S2 腾讯只返旧值 0 只；S3 真实同日冲突 0；S4 注入冲突 1 条被正确识别；S7 再启用幂等。限制：样本 40 只、无真实旧值滞后样本、TX 与东财同属"未验证独立性"（registry `upstream=unknown`）。

**20. 影子实际完成几个交易日与比较闭环？**
按新定义：①有运行记录 1 个（12-10 08:13 双目标日）②完整采集通过 1 ③比较闭环通过 1 ④各源完成（TX/DJ/EID 均有完成记录）⑤连续合格 **0**。**compare 已非 0**：12-08 目标日 TX/DJ 各 36 date_mismatch + 18 missing_both + 6 shadow_only；12-09 目标日 TX 36 **same_day_match**、DJ 36 shadow_older；conflicts 0。上一轮"compare 0"的解释到此作废。

**21. 哪些源已具备独立提交正式接入申请条件？**
DJ-03（历史回补 PILOT）、TX-01（当日容灾试点）、EID-01（证据级/裁判）。TX-03（长历史）因 46 个缺口回补 0 暂不提交；TX-02 同上游不提交；EM-03 冻结不提交。每个源单独申请，不必等齐。

**22. 下一轮必须完成的三项任务？**
① D-1 批准后执行部署（0050→0055 + rc34），并在 ≥180 分钟窗口内完成状态包/迁移/API 验证/回滚预案；② 部署后重新起算连续三个真实交易日验收（含"连续无新有效净值日""长期无新成功发布"两条告警）；③ 把 DJ-03/TX-01 从隔离 PILOT 推进到影子运行下的真实回补统计（按缺口队列分层抽样，出实际回补率），再谈正式接入。

---

## 14. 八项判定

| 维度 | 判定 | 依据 |
| --- | --- | --- |
| Date Integrity | **PARTIAL** | 未来标签拒写、更旧日期拒选、confirmed 只认第三方证据已落地；但 `flat_unproven` 仍占 canonical 行位（0.3032/0.3044），无法证明这 2,352–2,328 行"已披露" |
| Incident Recovery Readiness | **READY** | 真实 21:30 响应重放 + 隔离无 force daily 均证明可恢复发布且不污染历史指标；候选未部署 |
| Metric Integrity | **PARTIAL** | F-44 归档/重算/门禁已实现并验证；但**生产现库**仍是被事故改写的 12-04 basis，且 12-08 当前行只剩 9 行，未修复（需部署后重建） |
| Backup & Restore | **PARTIAL** | 见 §11：交叠被拒、错配注入被识别、rc34 复证 restore 出 8,293 文件 + 8 接口 200；但本轮备份未含 raw（`--include-raw` 未启用），历史 raw 缺 8,051 sha、F-29 哈希性能未解 |
| Normal Production Readiness | **NO-GO** | 生产仍 rc13/0050：F-31 index 恒失败、F-37 导致每窗口回退/跳过、12-09 净值无法转为有效日、G1 0/3 |
| Corrective Upgrade Readiness | **READY_FOR_APPROVAL** | 10 条中 7 ✅ + 2 ⚠️ + 批准未给 |
| Production Deployment | **NOT_AUTHORIZED** | 未获批准，生产变更 0 |
| Source Integration | **PARTIAL** | DJ/TX/EID 各有隔离证据；无源达到"可写 canonical 的正式接入"标准 |

---

## 15. 阻断项与下一步

**阻断（按影响排序）**
1. **G8 未授权**：不批准则生产长期停滞（无新有效净值日 → 无新发布）。
2. **生产指标已被污染**：`fund_metric` end=12-04 74,331 行、12-08 仅 9 行；需部署后用 `metrics_consistency` + 重算修复（不得手改）。
3. **F-39 残留**：`flat_unproven` 无法自证，需按 §5.1 对约 1,043 只多日同值基金做样本级历史接口核验。
4. **F-10 历史 raw 缺失 8,051 sha**：只影响存量溯源，不阻断新数据。
5. **F-21 无人值守**：Docker Desktop 随登录，12-10 07:30 已实际漏跑一次（08:00 补跑）。

**下一步（按顺序）**
D-1/D-2/D-3/D-4/D-5 裁决 → 升级前状态包（含 raw，PROTECTED）→ 部署 → 三交易日验收 → DJ/TX 影子回补统计 → 源接入申请。
