# F-111 `alert_conversion` 与健康/告警语义取证

- 采样时间：2026-12-13T14:39:46+08:00（Asia/Shanghai）
- 生产：fundana:1.0.28 / schema 0067 / fundana-api + fundana-scheduler 均 healthy
- 仓库 HEAD：5d86614（2026-12-13T01:15:33+08:00）
- 方式：代码阅读 + 生产只读探针（`mode=ro`）+ 内存库隔离验证（真实行数据，不写生产）
- 证据文件：`alert_conversion.json`（同目录），探针 `_p_f111_*.py`、原始输出 `_health_now.json` / `_dist.json` / `_sem.json`

## 一句话结论

**`alert_conversion` 在代码里不存在**（全仓 0 命中、容器内 0 命中、`git log -S` 只命中两个文档提交），F-111 三轮 OPEN 的根因是**标签没有代码锚点、不可证伪**。
与描述相符且可复现的真实缺陷是同一件事的另一个名字：**「受控跳过 / 门禁告警」被转换成技术失败**的规则只落地了两处，第三处（`_run_block`）漏了 —— 于是同一行 `run` 在 `checks.run` 与 `technical_status` 上给出相反结论，而 HTTP 503 只看前者。

## 1. 代码锚点：不存在同名符号（已验证）

| 检索 | 结果 |
|---|---|
| `grep -rn 'alert_conversion' fundana/` | 0 命中 |
| `docker exec fundana-api grep -rn 'alert_conversion' /app --include=*.py` | 0 命中 |
| `git log -S 'alert_conversion'` | 仅 `5d86614`、`12786a0` 两个文档提交 |
| 报告引用 | `audit/reports/current/audit_report.md:2185`（F-85「把告警当转换失败」FIXED）、`:2491`（F-111 仍未修）；`findings_closure_matrix.md:769/787/809`；`next_phase_plan.md:15` |

补充：closure matrix 里 F-85 实际是「平值份额」问题，说明 Stage 6.15 把四个新问题误套 F-85…F-88，编号已复原为 F-111…F-114 —— **F-111 从诞生起就只有标签**。
`fundana/alerts.py`（194 行）是产品告警扫描器（nav_missing/nav_stale/drawdown/manager_change/scale_*/style_drift），与 conversion 无关。

## 2. 真正的转换缺陷：三处，口径互不一致

1. **`fundana/ops_health.py:702-708`（`_run_block`）** —— 直接读原始 status：
   ```python
   elif last["status"] in ("failed", "aborted"):
       data["status"] = "fail"
   ```
   受控跳过（`no_effective_nav_date` 且 misrecord 评估通过）在这一层就是 fail。
2. **`fundana/ops_health.py:1093-1098`（`_technical_block`）** —— 同一行改走 classify：
   ```python
   outcome = health_mod.from_run_row(last)
   if outcome and outcome["outcome"] == health_mod.FAILED: problems.append(...)
   ```
   而 `fundana/health.py:148-155` 会把 `failed + no_effective_nav_date`（misrecord 评估通过）与 `failed + blocked_by` 降为 `CONTROLLED_SKIP`。
3. **`fundana/ops_health.py:1017-1028`（`_scheduler_block`）** —— 已经做对的参照实现（F-96）：
   ```python
   if outcome["outcome"] == health_mod.FAILED: status = "fail"
   elif outcome["outcome"] == health_mod.CONTROLLED_SKIP: status = "ok"
   ```

**结论：转换规则写了两遍、漏了第三遍。** 另有 `_stall_block`（`ops_health.py:1060-1072`）把 busy/pending 一起算作「没有成功的窗口」，与 `_business_block`（`1127-1132`）明确排除 busy/pending 的规则相反。

HTTP 面（`fundana/api/server.py:391-405`）：`healthy = data.get("status") != "fail"`，`status` 只由 blocks 取 worst —— `technical_status` 不参与，因此 `technical_status=fail` 时端点仍 200。

## 3. 生产证据（30 天：2026-11-13T14:39 → 2026-12-13T14:39，151 个 run）

**status 分布**：success 92 / skipped 37 / failed 15 / abandoned 4 / partial 3（分母 151）。
**mode 分布**：daily 66 / fuse 29 / screen 29 / nav-fuse 12 / initial 4 / lifecycle-sync 3 / holdings-repair 2 / corporate-actions 2 / fees-recompute 2 / maintenance 1 / research 1。
**status|reason 分布**：`success|-` 92、`skipped|-` 30、`failed|-` 14、`skipped|coverage_below_publish_threshold` 5、`partial|-` 3、`skipped|no_new_effective_date` 2、`failed|no_effective_nav_date` 1、`abandoned|heartbeat_silent_*` 2、`abandoned|stage611 lifecycle-sync…` 2。

daily 66 轮：**scheduler-slot 仅 24 轮，manual/adhoc 42 轮**（明细见 JSON `run_distribution.daily`，含每轮 trigger/开始/结束/status/reason）。daily 的 status 分布：skipped 36 / failed 15 / success 14 / abandoned 1 —— 也就是说「日更窗口」里有 42 轮是人手/补跑触发的，`_stall_block` 把它们和 07:30/22:50 的排班轮同等计数，阈值 3 的含义因此偏松。另有 **37 个 skipped 中 30 个 notes 里没有任何 reason 码**（只有 `types=bond force=False`），`_stall_block._reason()`（`ops_health.py:1051-1055`）会退化成把 status 字符串当原因显示。`exit` 字段不可得：run 表无 exit 列，逐轮退出码只存在于 `scheduler-heartbeat.json` 的 `last_exit`（仅最后一轮）。

**gate**：`publication_gate` 全量 92 条 —— **warning 92 / blocked 0 / pass 0**，`blocks_json` 全为 `[]`；warning 码恒为同 4 个（`validation_cross_source`、`valuation_unavailable`、`stale_publication`、`dsr_skill`）。最近 20 条同样 20×warning（2026-11-11 → 2026-12-12）。`publication_attempt` 15 条：committed 14 / failed 1（2026-12-09 `publication_older_than_current`）。`publication` 101 条全 committed。
→ 「告警」字段在生产上**没有任何区分度**，用它证伪「告警被当失败」在结构上不可能。

**当前 `/api/v1/health/daily`（HTTP 200）**：`status=warn`、`technical_status=ok`、`business_status=warn`、`business_state=blocked`、`stale_minutes=45`、`reaped=[]`。逐项判定：

| block | status | 判定 |
|---|---|---|
| run | ok | 真实（最近一轮 20261213T073000-daily-c3709f skipped / no_new_effective_date） |
| nav | ok | 真实（有效净值日 2026-12-11，池 8742 只覆盖 95.49%，筛选池 8348 只，未知生命周期 92 只） |
| publish | ok | 真实（gen102，2026-12-12T22:58:33，nav_as_of 2026-12-11，落后 2 自然日 / 0 交易日） |
| scheduler | ok | 真实（心跳 13s，last_exit=0，last_outcome=controlled_skip） |
| stall | ok | 真实（连续 1 个窗口，原因 no_new_effective_date，< 3 阈值） |
| gap | warn | 真实业务问题（5743 缺口待回补，放弃重试 567，最早 2026-11-27） |
| cross_source | ok | 真实（7 天 1462 条可比 / 62 业务日，不一致率 0.00%） |
| raw_evidence | warn | 真实业务问题（404 条原始响应缺失，重取成功 96 / 失败 64） |
| technical | ok | **口径可疑**：与 checks.run 用的是两套判据（见 §2） |

## 4. PENDING 语义：会不会永久掩盖 hang

- **判定**：`fundana/health.py:40` `PENDING_STATUSES={"running","started","in_progress","queued"}`；`ops_health.py:712-714` 对 `running` 一律 `ok`。
- **超时**：只有心跳静默判据 —— `ops_health.py:39-44` `stale_minutes=max(5, ops.stale_run_minutes)`（默认 45），`47-65` `stale_runs()` 用 `COALESCE(heartbeat_at, started_at) < cutoff`。**不存在墙钟上限（无 max_runtime）**。
- **心跳来源**：`run.heartbeat_at`，写者是 `fundana/db.py:179-193` `touch_run` ← `db.py:207-220` `RunStages.append`（每落一条 `run_stage` 刷新一次）。调度器进程心跳另存 `var/state/scheduler-heartbeat.json`（`ops_health.py:972-974`，阈值 900s）。
- **最长间隔**（最近 14 个 daily 的 `run_stage.recorded_at` 序列）：**max 4.2 min**，p50 0.03 min。阶段粒度就是心跳粒度，45 min 阈值约 10× 余量 → 单个长阶段（如 metrics 全量）超过 45 min 会被误判僵尸（假阳性）。
- **永久掩盖**：**会，但只在「心跳还在刷」的形态下**。隔离验证（真实行数据 + 内存库）：
  ```
  started 30h ago, heartbeat 5 min ago  → run_block=ok, stale=0, would_be_status=ok
  started 30h ago, heartbeat 44 min ago → run_block=ok, stale=0, would_be_status=ok
  started 30h ago, heartbeat 46 min ago → run_block=warn, stale=1, would_be_status=fail
  ```
  再叠加 `technical_status` 不进 HTTP 判据 → 这类 run 在端点上永远是 200/ok。
- **真实僵尸**：`20261117T073000-daily-3eccf5` 最后阶段 `fuse` 落在 2026-11-17T07:32:17，之后静默 **4848.1 min**，直到 2026-11-20T16:20:23 才被回收 —— 因为 `reap` 只在日更开跑时调用（`fundana/daily.py:382`），而 11-17 07:30 之后直到 11-20 11:04 没有任何 daily 启动，期间它一直挂着 `running`。检测延迟上限 = 到下一个日更窗口。

## 5. 反例（run_id + 原始 status/reason + 期望语义）

| run_id | 原始 | health.classify | checks.run | 期望 |
|---|---|---|---|---|
| 20261211T213000-daily-4351d5 | failed / no_effective_nav_date（采集已到 8111 只 92.78%，到期口径 96.38%） | controlled_skip | **fail** | ok（受控跳过）+ HTTP 200；当前 technical=ok 与 run=fail 自相矛盾 |
| 20261117T073000-daily-3eccf5 | abandoned / heartbeat_silent_4850.4min | failed | **warn** | fail，且 45 min 内可见 |
| 20261120T213001-daily-677bcd | failed / publish_guard_precheck `screen_run_not_success: status=done` | failed | fail | fail 正确（真门禁缺陷，已由 `guard.py:125-131` 修复） |
| 20261213T073000-daily-c3709f | skipped / no_new_effective_date | controlled_skip | ok | ok（合法门禁），当前一致 |
| 20261208T073001-daily-ab8b5c | failed / `as_of_mismatch: nav_as_of=2026-12-04 != 2026-12-07` | failed | fail | fail 正确 |
| 20261209T213002-daily-c27253 | failed / `publish_exception: publication_older_than_current` | failed | fail | fail 正确（attempt 同轮 1 条 failed） |
| synthetic-running-30h | running / heartbeat 5 min | pending | **ok** | warn/fail（无墙钟上限） |

## 6. 最小修复方案（5 条，均不降门禁、不把真失败记 skip）

1. **`ops_health.py:702-714`** —— `_run_block` 改用 `health.from_run_row(last)`：FAILED→fail、CONTROLLED_SKIP→ok（detail 带 reason）、PENDING→ok、BUSY→warn、abandoned 仍 fail（比现状更严）；保留 `raw_status`。
   反例测试：4351d5 → `ok`/`controlled_skip`/200；677bcd（failed 无 reason）→ `fail`/503；3eccf5（abandoned）→ `fail`。
2. **`ops_health.py:1060-1072`** —— `_stall_block` 统一走 classify，consecutive 只累计 FAILED+CONTROLLED_SKIP，BUSY/PENDING 单列 `pending_windows`。
   反例测试：`[BUSY,BUSY,CONTROLLED_SKIP]` → consecutive=1 / ok / pending_windows=2；`[CONTROLLED_SKIP×3]` → warn；`[SUCCESS,…]` → ok。
3. **`ops_health.py:673-715`** —— 增加墙钟上限 `ops.max_run_minutes`（默认 180；成功轮实测 291s，僵尸 291023s）：超阈值→warn 并写明已跑时长与最后阶段，超 2×→fail。
   反例测试：30h/心跳 5min → warn（不再 ok）；170min/心跳 2min → ok（不误伤）。
4. **`ops_health.py:1270-1288` + `api/server.py:401-405`** —— `status_effective = worst(blocks, technical)`，503 用它；payload 保留 `status`/`technical_status` 原值；加断言 `checks.run.outcome == technical.last_run_outcome.outcome`，不一致写入 `technical.problems`。
   反例测试：run=ok + technical=fail（46min 无心跳）→ 503 `daily_unhealthy`；两者 ok → 200。
5. **`publish/gate.py:1456` + `ops_health.py:952-961`** —— 不改 status 语义，只加 `warning_count`/`blocking_count`/`warning_codes` 并写进 `checks.publish`，让「已知缺口」与「门禁失败」可分辨。
   反例测试：warnings 4 码 + blocks=[] → status=warning、blocking_count=0、checks.publish=ok；blocks 非空 → blocked + fail；两者皆空 → pass。

## 7. 局限

- `alert_conversion` 无代码锚点；本报告给的是「与描述相符且可复现」的缺陷。若上游任务书另有所指，需要符号/文件位置。
- 历史时点**不可回放**：`snapshot(now=...)` 只影响 age 计算，三个块一律取「当前最新行」，因此 11-21 / 12-05 / 12-12 当时的端点输出无法用 `now` 复现（实测 5 个历史时点返回完全相同的 body）。相关结论改用「真实行 + 内存库」隔离验证。
- run 表无 exit 列；逐轮退出码不可得（unverified）。`run_stage` 只有 `recorded_at` 单时间戳，心跳间隔用相邻阶段差近似；尾段负值（finished_at 早于最后一条 stage 0.8–5.0 min）说明存在 finish 之后仍追加阶段的顺序问题，未深究。
- 30 天窗口边界敏感：14:28 采样 154 run / 67 daily，14:39 采样 151 run / 66 daily，差异来自窗口起点右移。
- HTTP 503 结论为代码推断 + 隔离验证，未对生产端点构造 fail 场景（只读约束）。
- 代码实现 / 隔离验证 / 生产生效三态：本文所有「期望」均为代码实现层；隔离验证仅覆盖 §4、§5 的 synthetic 与真实行回放；生产生效为 0 条（未部署任何修改）。
