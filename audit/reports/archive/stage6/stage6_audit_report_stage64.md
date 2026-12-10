# Stage 6.4 实施与审计报告（净值日期安全性收口 · 最终候选验收 · 多源影子）

- 本轮开始：2026-12-09 19:14:12 +08:00
- 本轮取证截止：2026-12-09 21:20 +08:00（自然窗口 21:30 见 §12，未发生则记 PENDING）
- 仓库：`C:/Users/nick/Documents/fund/fund`（工作树，未提交）
- 最终候选镜像：`fundana:1.0.2.1-rc30` / `sha256:b3f15ad8d4506d649bc40f9f475f11036b31d614f21766cdfd7399f919b7a178` / manifest `sha256:674b28adc624f68530253cfc3ca4c29c61682a918b47f0267115f5c94457b55e`
- 生产：`fundana:1.0.2`（rc13 `sha256:83446bf2…`）、schema 0050、generation 96 `25b882d696c04f74851e5d525a0e75fa`、nav=metric 2026-12-08、池 8,228 / 覆盖 7,502 = 91.18%、缺口 2,096
- **本轮生产变更数量：0**（只读 URI 查询；未迁移、未切镜像、未改配置、未写库）

> 阅读约定：凡"代码实现 / 隔离验证 / 生产生效"三态不一致的，正文逐项标注。历史报告结论只在标注版本与时间时引用，不作为本轮结论。

## 1. 生产基线（19:14 起读，20:09 与 21:09 复核）

| 项 | 19:14 基线 | 21:09 复核 | 判定 |
| --- | --- | --- | --- |
| API / scheduler 镜像 | rc13 `83446bf2…` | 同 | 未变 |
| schema | 0050_publication_recovery.sql | 同 | 未变 |
| generation / publication_id | 96 / `25b882d696c04f74851e5d525a0e75fa` | 同 | 未变 |
| nav_as_of = metric_as_of | 2026-12-08 | 同 | 未变 |
| 应披露池 / 覆盖 | 8,228 / 7,502 = 91.18% | 同 | 未变 |
| 未解决缺口 | 2,096 | 2,096 | 未变 |
| 今日 daily 轮次 | 1（07:30 success trigger=auto） | 1 | 未新增 |
| index 阶段 | failed（chinabond `name 'raw_origin' is not defined`，F-31） | 同 | 未部署修复 |
| 心跳 | 21:08:43，next 21:30，last_exit 0 | 同 | 正常 |

## 2. 最终候选镜像身份与构建

- 构建：`docker build -t fundana:1.0.2.1-rc30 --build-arg GIT_SHA=stage64-rc30 --build-arg BUILD_VERSION=1.0.2.1-rc30 --build-arg BUILD_DATE=2026-12-09T20:25:00+08:00 -f deploy/docker/Dockerfile .`
- image id `sha256:b3f15ad8d4506d649bc40f9f475f11036b31d614f21766cdfd7399f919b7a178`；manifest list `sha256:674b28adc624f68530253cfc3ca4c29c61682a918b47f0267115f5c94457b55e`
- LABEL：`org.opencontainers.image.version=1.0.2.1-rc30`、`org.opencontainers.image.revision=stage64-rc30`、`fundana.build.git_sha=stage64-rc30`
- **revision 是构建标识，不是 Git commit**（本轮 git 可用，见 §17，但按纪律不提交）
- 源码一致性：121 个 `fundana/**/*.py` + `deploy/docker/scheduler.py` 与工作树 sha256 全等；migrations 到 0052；Dockerfile / entrypoint.sh / hygiene.py / compose.yaml 逐文件 SAME
- 构建期 `deploy/docker/hygiene.py --mode image` 通过（无 .env/.key/*.db/audit/backups 残留）
- rc29（`867033b5…`）被 rc30 取代：rc29 缺 F-41（restore 不还原 raw.tar.gz），实测 restore 返回 `raw_files=null`；rc30 同一份备份 restore 得 `raw_files=930`

## 3. F-39 净值日期安全性（P0）

### 3.1 实现（fund/fundana/collect.py）
- `_snapshot_write_verdict(conn, showday, rows, business_date, min_sample=50, prev_match_ratio=0.90, cur_match_ratio=0.60)`：**批次三档** verdict
  - `normal`：`prev_ratio >= 0.90` 且 `cur_ratio <= 0.60` → 标签与值一致，按 showday[0] 写
  - `suspect`：反向（cur 高、prev 低）→ 标签超前，整批**不写**
  - `unknown`：两档都高/都低（混合披露）、样本不足、参照缺失、标签为空或逆序 → 整批**不写**
- 判据是 **cur / prev 双字段交叉命中**，不是"cur 与上一日相等的比例"——避免债基连续多日同值（实测平盘率 9.7%~47.1%）把标签正确误判成错位。
- `label_not_today` 早间分支：showday[0] != business_date 时直接按标签写（早间跑的是上一交易日，不是错位）。
- **行级过滤**（批次 normal 之后仍逐只过滤）：若某只 `cur == canon[showday[1]]` 且 `prev != cur` ⇒ 该只尚未披露，`laggard_skipped` 不写今日。平盘基金（cur、prev 都等于参照）仍写。
- 写策略字段：`write_policy=label_verified | deferred_unverified_label`；不写时 `nav_date` 回落 showday[1]，`include_previous=False`，`deferred_rows` 记录被延后行数。
- 上游自报日期不被覆盖：`showday`、`verdict_*`、`raw_sha256` 原样进 `run_stage.detail_json`。
- daily 侧：`write_policy != label_verified` 时整轮记 `deferred_unverified_label` 并给出延后行数，不进入指标与发布。

### 3.2 测试（tests/test_collect_snapshot_labels.py，19 项，全 OK）
对应 §5.4 的 16 个场景：
1. 全部未披露 → `test_all_undisclosed_is_suspect_and_writes_nothing`
2. 全部正常披露 → `test_all_disclosed_writes_today`
3. 10/30/50/70/90% 混合 → `test_mixed_disclosure_ratios`
4. 已披露但当日与昨日同值 → `test_flat_disclosed_rows_still_written`
5. 连续多日同值 → `test_consecutive_identical_values_are_ambiguous`
6. 历史同日修订 → `test_same_day_revision_is_recorded`
7. 样本 < 50 → `test_insufficient_sample_is_unknown_and_never_writes`
8. 参照本身被污染 → `test_polluted_reference_is_unknown_and_keeps_trusted_rows`
9. 参照日期不存在 → `test_missing_reference_rows_is_unknown`
10. 标签异常/空/逆序 → `test_empty_label_is_provider_null`、`test_reversed_label_order_is_unknown`
11. 周末/节后首个交易日 → `test_first_trading_day_after_weekend_uses_label_date`
12. 晚间尾部延迟披露 → `test_tail_disclosure_deferred_then_filled_next_run`
13. 同一 raw 重复处理幂等 → `test_same_raw_twice_is_idempotent`
14. 真实事故形态 → `test_incident_shape_writes_no_phantom_rows`
15. 日频/周频/稀疏混合 → `test_mixed_cadence_sample_counts_only_comparable_rows`
16. 多商业渠道同值不作日期证据 → `test_other_vendor_rows_are_not_used_as_date_evidence`
另加 `test_flat_noise_does_not_break_normal_verdict`（平盘噪声不破坏 normal）。

### 3.3 真实证据
- 生产 12-09 20:07 实跑（隔离）：showday [2026-12-09, 2026-12-08]、verdict `normal / labels_match_values`、prev 7,771/7,771 命中、cur 1,186/4,157（28.6%）→ 只写已披露 4,157 行，未披露行未写。
- 12-08 13:25 真实 raw `775ed21d…`（t=8 状态快照，值是 12-07）与 23:01 raw `8ba5865f…`（nav 快照）在隔离副本回放：verdict normal、written 7,760、laggard_skipped 2、coverage 91.2% → **标签与值一致时正常放行**。
- 事故形态（12-08 早间 raw `3b558e01…`：showday 声称 12-09、值仍是 12-08）：`labels_ahead_of_values` → 整批不写（`test_incident_shape_writes_no_phantom_rows` 复现）。

### 3.4 残留风险（如实记录，不宣称已消除）
- 三连平盘（cur、prev 都等于参照）的未披露基金仍可能被写成当日行。生产 12-08 快照实测：同值命中 ≥4 个日期的基金 463 只、3 个 580 只，即约 1,043 只存在这种形态；写出的值等于前一日净值，不改变数值，但会产生"日期存在、实际未披露"的行。
- 该残留由 `validation_date_alignment` 与 `provenance_integrity` 兜底（见 §5），不是静默通过。

## 4. 生产历史净值污染只读检查（P0）

工具：`audit/2026-12-api-audit/stage6/prod_contamination.py`（只读 URI，结果 `prod_contamination_result.json`）

| 检查 | 结果 |
| --- | --- |
| 库内最大净值日 | 2026-12-08（无未来日期） |
| em_b1 行数 / 基金数 / 日期范围 | 184,800 / 7,859 / 2026-10-30..2026-12-08 / 35 个 raw |
| em_b1_prev 行数 / 基金数 / 日期范围 | 14,670 / 7,490 / 2026-11-02..2026-12-03 / 7 个 raw |
| 跨多日 raw | 仅 3 个，全部是"同一快照既写 cur 又写 prev"（11-18/11-19、11-20/11-23、11-05/11-06），合计 29,347 行，可由 prev 回补解释 |
| prev 与 cur 同 raw 同日 | 空 |
| 未来日期行 / 周末行 | 0 / 0 |
| 相邻日同值 | 12-08 vs 12-07 = 922 / 7,742 = 11.9%（债基正常平盘） |

**结论：生产无已确认污染、无疑似污染。** 不因两只基金同值或批量相等比例推断污染（§5.1 的告诫已遵守）。

## 5. 门禁与溯源（本轮新增证据）

- `validation_date_alignment`：隔离场景 A 用 20:00 实时数据（披露 28.6%）跑 12-08 业务日，date_issue = 575/8,703 = **6.61%**（date_shift_suspected 411 + undetermined 164）→ 超过 5% 阈值 → `publication_blocked`。**这是 F-42**（见 §18）：门禁本身工作正常，但 21:30 窗口在披露未完成时会长期被阻断。
- `provenance_integrity`（gate.py:975-1003）：每条源事实的 `raw_sha256` 必须能在 `raw_object` 找到。DJ 融合预演直接写入 508 行 `nav_source='dj_nav'`（raw_sha256 无对应 raw_object）→ `publication_blocked: provenance_integrity`。**门禁按设计拒绝无溯源数据**。
- 发布签名（F-30 第二层）：`input_digests` = nav 摘要（nav_as_of 当日）+ universe(hash/size/covered) + metric(rows/max_end) + thresholds(batch/rows/created_at)，不含 context_id/run_id/时间戳。

## 6. F-37 有效净值日口径（P0）

生产只读实测（`f37_effective_date.json`，rc29/rc30 + `fundana-var:ro`）：

| 指标 | 数值 | 说明 |
| --- | --- | --- |
| 应披露池 | 8,228 | should_disclose |
| exact_date_coverage | **7,502 / 8,228 = 91.18%** | **唯一正式门禁口径**，未改 |
| expected_disclosure_coverage | 7,454 / 7,551 = 98.72% | 按各自披露节奏折算 |
| usable_nav_coverage | 8,002 / 8,228 = 97.25% | 可用净值（含容差日） |
| overdue_disclosure_rate | 102 / 8,012 = 1.27% | 到期未披露 |
| unknown_schedule | 80 | 披露频率未知，不进分子 |
| 节奏分类 | daily 7,544 / weekly 468 / irregular 15 / lifecycle_pending 121 / unknown 80 | |

- `eligible` 口径只用于**选择有效净值日**，正式覆盖率仍用 exact_date 的 90% 门禁；日期对了但全池不足会照常暴露。
- 隔离实测（场景 A/B）：`nav 12-09 部分披露 4,157 行（47.6%）` 时，有效日回落到 12-08（91.2%），publish 通过；若 12-08 也跌破 90%，门禁照常阻断（未验证到该分支的实跑，代码路径见 gate.py:714-800）。
- 新基金集合（`f37_universe_cohorts.json`）：by_reason included 8,088 / discovered_today **514** / lifecycle_liquidated 445 / unknown_lifecycle 99 / no_nav_never 40 / stale_no_nav 28 / grace 1 = 9,215。514 只 **estab_date 全 NULL、first_seen 全为 2026-12-08**、其中 275 只有当日净值、284 只有过净值 → 是"本次新入库/首次发现"，**不是新成立基金**；全库 estab NULL 共 686。不得因 first_nav_date 缺失就判"不该披露"。

## 7. F-30 前置跳过与同日修订（P1）

- 第一层（daily.py `skip_decision`）新增 `same_day_revisions`：统计 `fund_nav_revision.detected_at > 最近一次 committed publication.created_at` 的条数，>0 时返回 `(False, "same_day_revision")`，不跳过。缺表/异常返回 0（宁可多跑一轮）。测试 `tests/test_daily_no_force.py::SameDayRevisionTest` 3 项。
- 隔离实测（s64-a = 真实 0050 副本，两个源都 pin 到 12-08 真实 raw）：
  - RUN A1 → 发布 **gen97** `2124b40c1fef4dde858a57970007a46e`（run `20261209T204643-screen-2e3df6`，nav=metric 12-08），`verify --db` ok
  - RUN A2 → **controlled_skip**，`notes.reason=no_new_effective_date`（prev_max 12-08、prev_effective 12-08、metric_current_pct 100.0、same_day_revisions 0）
- 隔离实测（s64-b = gen94 12-08 20:57 备份 → 迁移 0052）：
  - RUN B1 → 有效净值日 **12-07 → 12-08 推进**（prev 回补 7,771 行），发布 gen95 `cd5aaba7e19040cdb8bde41eecbc0b43`
  - RUN B2 → 发布 gen96 `073389050f3e4603879bab3375b27ffd`，`reason=material_change, changed=["inputs"]`，`duplicate_of_current` 仅 warning
- **B2 为何产生新 inputs（逐项核实，不是"全表 SHA 不同就重发"）**：`universe.covered` 7,771 → **7,773**（两轮之间有 2 只基金补到 12-08 净值），nav 摘要随之变化（rows 7,771 → 7,773）；boards 完全一致；context_id / run_id / 时间戳按设计不进签名。tracker：entered 5 / held 32 / returned 19 / exited 16，gen95 被 superseded，**持有天数、换手、连续入榜次数不因同日多次发布而虚增**（F-34 BY-DESIGN 语义保持）。

## 8. 备份一致性（P0）：raw63 失败 + 新状态包恢复

### 8.1 raw63 失败处理（代码 F-40）
- 现场：`backups/raw63/20261209T165224-raw63`，`reports_consistent_with_db=false`（DB gen94 / reports gen95），属**备份期间并发发布**，不是"成功恢复点"。
- 处理链：`backup.create()` 不一致 → manifest `valid=false` + `FAILED` 标记文件；`cli.cmd_backup` 自动重试一次，仍不一致 → 打印 `[FAIL] 已保留失败现场但标记为无效恢复点` 并 **return 1**；`is_valid()` / `latest()` / `prune_old()` / `verify()` / `restore()` 全部按无效处理；`deploy/docker/scheduler.py::run_backup` 把退出码写入 `last_backup_exit`，`check_health` 判不健康。
- **未修改 manifest 的一致性字段把它变成成功备份**；失败现场保留。

### 8.2 新完整状态包（含 raw）与恢复验收
- 备份：`backups/s64-bk/20261209T194327-s64-state`（隔离卷 s64-bk，源为 0052 / gen95 / nav 12-08 的隔离库）
- `verify()` → ok，problems []；DB quick_check ok
- `restore()`（rc30，新卷 s64-restore）：`ok=true`、`problems=[]`、**restore_s 364.0**（db_copy_s 198.8 / reports_extract_s 2.7 / **raw_extract_s 0.6**）、**raw_files 930 / raw_bytes 90,412,050**、report_files 8,062、startable true、recovery_point gen95 / nav 12-08 / schema 0052 / reports_generation 95 / reports_consistent true
- rc29（无 F-41）对同一份备份：`raw_files=null / raw_bytes=null / raw_extract_s=null` → 证明 F-41 是真实缺陷而非测试假象

### 8.3 生产 raw 真实体量（只读）
- `/app/var/raw/sha256/**/*.gz`：**910 个文件 / 89,090,506 B**
- `raw_object`：**91,973 行**（original 91,948 / refetch 25）
- 净值行引用的 8,738 个 sha 中 **8,051 个没有对应文件**；状态快照引用的 22 个 sha 中 8 个没有文件
- 结论：**raw.tar.gz 只覆盖幸存原始响应**，历史 raw 已大面积缺失（F-10 未关闭）；不得把 raw 备份当作"完整历史原始证据"

## 9. 0052 迁移范围与验证（P0）

- `0051_gap_schedule_state.sql`：nav_gap_queue 加 `schedule_class / gap_state / state_reason / state_checked_at` + `idx_nav_gap_state`；不改 attempts/next_attempt_at/gave_up_at，不删行。
- `0052_gap_evidence.sql`：nav_gap_queue 加 `evidence_level / next_check_at / recheck_reason` + `idx_nav_gap_next_check`；**只加列，不涉及任何多源生产观测表**（nav_obs_v2 等只在 source6 影子库）→ 与"多源生产落库迁移"是不同范围，需另行审批。
- 表数量口径：生产 0050 与隔离 0052 **都是 75 = 用户表 73 + sqlite 内部 2**；"73 vs 75" 只是统计口径差。
- 隔离验证：
  - s64-a（真实生产 0050 副本）：应用 0051+0052，表 73
  - s64-b（真实 0043 备份）：一次应用 **0044–0052 共 7 个迁移**，表 73
  - **幂等**：对已 0052 的库再跑 `bootstrap --migrate` → `迁移: 无新增`
  - 迁移后历史 publication 不变（gen94/gen95/gen96 行完好）、`verify --db` ok、FK 检查 0 违例
  - 迁移实现为单事务（F-36：`sqlite3.complete_statement` 切分 + 单事务 + 失败整份回滚）

## 10. 最终镜像完整回归

| 环境 | collected | ran | passed | skipped | failed | errors | 耗时 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 宿主工作树（.venv 3.12） | 1,266 | 1,266 | **1,255** | 11 | 0 | 0 | 98.4s |
| rc30 镜像内 | 1,266 | 1,266 | **1,254** | 12 | 0 | 0 | 101.7s |

- 镜像内多 1 个 skip：`tests/test_publish.py` 的 zstd 命令行用例（镜像无 zstd CLI）
- 命令：`docker run --rm -e TZ=Asia/Shanghai --entrypoint python -w /app fundana:1.0.2.1-rc30 -m unittest discover -s tests -t .`
- 不以"测试数量增加"为验收目标。本轮实际新增：`tests/test_collect_snapshot_labels.py` 19 项（19:23）、`tests/test_daily_no_force.py::SameDayRevisionTest` 3 项（19:47）、`tests/test_batch_e.py` raw 还原 2 项（19:53）。`fundana/publish/signature.py`（13:53）与 `fundana/publish/gate.py`（12-08 20:32）**本轮未改**，签名与门禁沿用 Stage 6.3 实现

## 11. 真实生产副本端到端验收（场景 A / 场景 B）

### 场景 A：真实生产 0050 状态副本（s64-a）
- 来源：`fundana-var:ro` 在线副本（`backup._copy_db`，7.2G）+ `fundana-reports:ro`（8,292 文件 / 546M，`cp -a` 保留 symlink；`shutil.copytree` 会把指针变成真实目录，首次因此被 `指针位置是真实目录，拒绝覆盖` 拦下）
- 迁移：0050 → 0051 → 0052，表 73（用户表），耗时 2s

| 轮次 | 镜像/数据 | 结果 |
| --- | --- | --- |
| A0-a（业务日 12-08，20:00 实时） | rc29，未 pin | snapshot verdict normal/**label_not_today**、written 4,157；run `20261209T200039-daily-4810b5` **failed**：`validation_hard_block, validation_date_alignment` |
| A0-b（业务日 12-09，20:07 实时） | rc29，未 pin | verdict normal/**labels_match_values**、cur_ratio 0.2856、prev_ratio 1.0、written 4,157、coverage 7,779/8,742=88.98%、screening 4,157；batch `daily-39ec405841085860`：date_issue 575/8,703=**6.61%**（suspected 411 + undetermined 164）→ **F-42** |
| A1（业务日 12-08，pin 双源） | rc30 | **发布 gen97** `2124b40c1fef4dde858a57970007a46e`（run `20261209T204643-screen-2e3df6`，nav=metric 12-08）；`verify --db` files ok 191 / db ok / problems []；8 榜 56/0/38/10/0/63/7/30 |
| A2（同输入再跑） | rc30 | `controlled_skip / no_new_effective_date`（prev_max 12-08、prev_effective 12-08、metric_current 100.0、coverage 91.2、same_day_revisions 0） |

- pin 的含义：`em_nav_snapshot` → raw `8ba5865f…`（12-08 23:01）、`em_status_snapshot` → raw `775ed21d…`（12-08 13:25，t=8，值为 12-07）。**只 pin nav 不 pin status 会得到"今日值 vs 昨日 canonical"的假冲突**，这是 A0 两轮失败的真实原因（不是 F-39 的锅）。

### 场景 B：gen94 基线 + 真实保存响应回放（s64-b）
- 来源：`backups/prod-pre102/20261208T205752-pre-1.0.2/fundana.db`（schema 0043 / gen94 / nav 12-07）+ 同目录 `reports.tar.gz`（指针 gen94）+ 生产 raw 补全
- 迁移 0043 → 0052（7 个迁移，表 73），幂等复跑无新增
- B1：nav **12-07 → 12-08**（prev 回补 7,771 行），发布 gen95，verify ok
- B2：发布 gen96（`material_change / inputs`，covered 7,771→7,773），verify ok
- 回放口径如实记录：使用**当时已存在的原始响应**（raw `8ba5865f…` 23:01、`775ed21d…` 13:25），业务日显式指定 2026-12-08 → 属"**带历史业务日的功能回放**"，不是严格 PIT 历史回放

## 12. 第五阶段自然窗口（A 轨）

| 窗口 | 状态 | 证据 |
| --- | --- | --- |
| 12-09 07:30 | **成功** | run `20261209T073001-daily-bf3406` success，trigger=auto，554.1s，nav 12-08，池 8,228 / 7,502 = 91.18%，gen96 |
| 12-09 21:30 | **失败**（`publish_exception`） | run `20261209T213002-daily-c27253`，592s，trigger=auto；nav_as_of 回退 12-04 → `publication_older_than_current`；见 §12.1 |
| 12-10 07:30 / 21:30 | PENDING | 未发生 |
| 12-11 07:30 / 21:30 | PENDING | 未发生 |

- 窗口计数：**尝试 2 / 通过 1 / 失败 1 → 1/6 通过**；完整交易日计数 **0/3**（一个交易日需要该日两个窗口都通过；12-09 晚间失败，故该日不通过）
- 12-08 23:01 的自动补跑属 rc11 事故恢复，**不计入自然调度验收**
- 12-09 21:30 之前：未出现 F-39 幻影行、未出现 F-37 有效日回退、未出现非法跳过或无意义重复发布、F-31 仍为已知失败（index 靠 `tx_index_kline` 兜住）、raw 备份无错配
- **12-09 21:30 出现 F-37 的生产首次暴露**（详见 §12.1）：有效日回退到 12-04，发布被 `publication_older_than_current` 拒绝。这不是幻影行，是分母缺陷导致的窗口失败

### 12.1 2026-12-09 21:30 窗口失败（生产故障，已记录未处置）

| 项 | 值 |
| --- | --- |
| run | `20261209T213002-daily-c27253`，failed，notes `publish_exception`，21:30:02→21:39:54（592s） |
| snapshot | 写 7,710 行 12-09（rc13 无守卫，按 showday[0] 全写） |
| run_context | `7758a0fad469ae2cc735d9c8528724a0`，nav=metric **2026-12-04**，universe 8,742 / covered 8,259 = 94.47%，screening 7,710 |
| validation_batch | `daily-e17592600f653e14` 17,077 行（same_day 8,257 / suspected 59 / missing 329 / undetermined 58） |
| 门禁 | precheck ok=true，warnings `formal_board_empty[bond_enhanced]` |
| 发布 | **拒绝**：`publication_older_than_current`（12-04 < 当前 12-08）；gen96 未变 |
| 锁/心跳 | fence 3，heartbeat 21:39:24，released 21:39:54；无 `database is locked`；窗口内 1 次 daily start |

**根因**：rc13 无 F-37 的 eligible 分母修正 → 12-09 覆盖 7,710/8,742 = 88.19% < 90% → 回退到最近 ≥90% 的 12-04（94.47%）→ 守卫拒绝更旧发布。属**已知缺陷的生产暴露**，不是新缺陷；候选 rc25+ 已修未部署。

**数据质量核查**（只读，21:42）：12-09 的 7,710 行中 6,649 行与 12-08 不同、1,052 行相同；按快照自身 `prev_unit_nav` 分类 = new_cur_prev_1208 **6,678** / flat_cur_eq_prev_eq_1208 **1,059** / no_cur 38 / cur_1208_prev_other 2 → **不是幻影行**（上游把 prev 更新为 12-08，1,059 只为真实平盘）。TX-03 在 21:42 对两组各 20 只全无 12-09 → 腾讯当日未更新，不能裁判同日数据。

**副作用**：`fund_metric_daily` 的 12-04 行被重写 25,179 条（21:30:20–21:38:00）；新增一套基于 12-04 的 screen_run/screen_pick（未发布）；publication/指针/state 未变。

**最小修复选项（未执行，需用户批准）**：A 部署 rc30（含 F-37 修正，但需 0052 迁移与维护窗口）；B 数据侧把 12-09 覆盖补到 ≥90%（需 +158 只，7,868/8,742）；C 观察 12-10 07:30 隔夜披露是否自然越过 90%。

## 13. G1–G8 状态

| 门 | 状态 | 证据 / 剩余条件 |
| --- | --- | --- |
| G1 三个真实交易日自然调度 | **FAIL（1/6 窗口、0/3 交易日）** | 仅 12-09 07:30 通过；12-09 21:30 **失败**（F-37 生产暴露，§12.1）；12-10/12-11 未发生 |
| G2 生产与候选身份明确 | **PASS** | 生产 rc13 `83446bf2…`；候选 rc30 `b3f15ad8…`（manifest `674b28ad…`）；源码 132 文件全等 |
| G3 候选在真实生产副本通过迁移/API/daily/发布/跳过/恢复 | **PASS** | 场景 A（0050→0052 + gen97 + skip）、场景 B（0043→0052 + nav 推进 + gen95/96）、API 9 接口 200（见 §14）、restore 364s |
| G4 最终镜像完整回归 | **PASS** | rc30 镜像 1,266 / skipped 12 / passed 1,254 / 0 fail |
| G5 完整状态包机制通过一致性及恢复验证 | **PASS（机制）/ 部署时另生成** | s64-bk verify ok + restore ok（含 raw 930 文件）；raw63 失败被正确标记为无效 |
| G6 维护窗口、写入隔离、启动顺序、停止条件、回滚方案明确 | **PARTIAL** | 方案见 §16 与 next_phase_plan；0052 迁移未获批准、21:30 阻断（F-42）未决策 |
| G7 无剩余上线阻断性数据正确性问题 | **PARTIAL** | F-39 已修并有 19 项反例；F-42（部分披露时门禁长期阻断）未决策；F-44（指标残留）未修；**F-37 在生产已实际造成窗口失败（§12.1）**，而该缺陷在候选版已修 → 升级本身是修复手段之一 |
| G8 维护窗口足以覆盖部署与回滚 | **PENDING** | 按实测重算（见 next_phase_plan §7）：停写 drain 25min + 状态包含 raw 25–30min + 哈希校验 10min + 迁移 3min + API 5min + 发布一致性 5min + scheduler 5min + 余量 15min = **80–100min**；若触发一次回滚再 +12min（restore 实测 364s）= **115–135min**。故原 09:00–11:00（120min）仅在无回滚时够用，建议窗口扩到 **08:30–11:30（180min）** |

**候选代码可提交审批：是。所有生产部署前置条件满足：否（G1/G6/G7 未过）。本次停写后的正式恢复点：尚未生成（未停写）。用户是否已批准部署：否。**

## 14. 隔离 API 与接口验证

场景 A 副本上以 rc30 起独立 API（隔离端口 18092，`-v s64-a:/app/var -v s64-a-reports:/app/reports`），9 个接口全部 200：`/api/v1/healthz`、`/health/daily`、`/funds/000003`、`/rankings`、`/publications/current`、`/report/current`、`/research/shadow_rank`、`/universe/coverage`、`/operations/status`。`health/daily` 返回 200 / status=warn（隔离副本无 scheduler 心跳），属 §14.2 允许的可解释临时告警；其余接口全部 200 且内容可读（`publications/current` 指向 gen97 `2124b40c…`、`rankings` 与 `research/shadow_rank` 有数据、`universe/coverage` bond_funds 9,215）。

## 15. 披露日历、缺口证据与实际消费

- 两套 reclass 结果的口径差异（§十一）：
  - 集合 A（`gap_queue_drill_result.json`，09:30，iso62 时代）：open 2,096 / not_expected 945 / not_due 386 / due 765
  - 集合 B（`gap_reclass_result.json`，14:10，weekly 规则修订后）：checked 2,087 / not_expected 1,362 / not_due 510 / due 215
  - 差异来自：①快照不同（2,096→2,087）②**披露节奏分类器修订**（daily 502→88、weekly 1,218→1,764）③取证时间与代码版本不同。两者都不是生产结论（生产仍是 0050、无 state 列）
- `gap_stats` 的 `due_now` 口径缺陷已修：旧实现只判 `next_attempt_at IS NULL OR <= now`，老队列该列全 NULL → due_now = 全部 2,096。新增 `due_by_time` 与 `due_by_state`，有状态时 `due_now` 取状态口径；测试 `test_gap_stats_due_now_uses_state_not_null_next_attempt`。
- 消费 ≠ 回补：模拟选取 765 条后 `open_after` 仍 2,096，只证明任务选择覆盖；`gave_up` 仍计入未解决，只有成功回补才 `resolved`。
- 生产未解决 2,096（historical 1,486 / missing_on_as_of 471 / never_nav 139，截至 21:09 只读）。

## 16. 多源影子（B 轨）

| 源 | 本轮证据 | 增量结论 |
| --- | --- | --- |
| DJ-03 | 分页 5 只：`equal_single_vs_paged` 全 true；213907 508 行（2024-11-06..2026-12-08，12-08 = 1.4482）；其余 4 只单行 1.0000 → `placeholder_suspect`；越界页返回 0 行且 total_items=0 | **唯一实际增量：213907（1 只 / 508 行）**；单位净值与累计净值在 213907 上相等（无分红），不得据此复制到其他基金 |
| EID-01 | 历史 200 抽样（199 只）：value 127 / date_only 6 / no_record 67；127/127 同日一致。证据落库 293 条（273 历史导入 + 20 本轮），`evidence_id=sha256(code|window|observed_at)`，唯一 id 293、冲突 0；channel value 205 / date_only 52 / no_record 36 | **裁判通道**，不覆盖 canonical；无披露时刻字段、HTTPS 不可用 |
| TX-01 | 350 只池 / 9 请求 / p50 142ms；screening 200/200 同日一致；missing_on_as_of 60 全 shadow_only；never_nav 40 missing_both；historical_gap 58 shadow_only + 2 match | **最新净值容灾可用**：200 只 screening 同日一致；当日缺口补不上（60/60 备用也没有当日值） |
| TX-03 | 18 只 / 46 个缺口日：回补 0 | 长历史容灾候选，本轮无增量证据 |

- 影子运行机制（`shadow_task.py`）：run_id `shadow6-<slot>`、ledger `shadow_ledger.json`、去重（ok/partial 视为已跑，`--force`/`--resume`）、断点续跑（按 `nav_obs_v2 WHERE run_id` 跳过已落库 code）、每源重试 2 次指数退避、EID 6s、幂等（raw 按 sha256 / 观测按 (code,vendor,nav_date) / 证据按 evidence_id）
- 实测：`shadow6-2026-12-09` 20:10:22→20:12:27，planned 60 / fetched 32 / parsed 1,515 / failed 0；重复调用返回 `duplicate_task`
- 影子库现状：nav_obs_v2 **56,095**（danjuan 55,770 / 67 只 / 2013-03-22..2026-12-09；tencent 307 / 154 只；csrc 18 / 18 只）、fetch_event 199、raw_object 103、eid_evidence 293、compare 0、conflict 0、source_run 1
- **影子真实运行交易日：1 天**（ledgered）。此前 3 批为一次性脚本，不计入连续交易日

## 17. 代码变更清单（本轮）

| 文件 | 变更 | 关联 |
| --- | --- | --- |
| `fundana/collect.py` | `_snapshot_write_verdict` 三档 + 行级 laggard 过滤 + `write_policy` | F-39 |
| `fundana/daily.py` | `deferred_unverified_label` 分支、`same_day_revisions` 接入 | F-39 / F-30 |
| `fundana/backup.py` | restore 还原 raw.tar.gz（F-41）；`_copy_db` 只读回退；不一致 → invalid | F-41 / F-40 |
| `fundana/cli.py` | `backup` 不一致重试 + rc=1 | F-40 |
| `fundana/ops_health.py` | `gap_stats` 增 `due_by_time`/`due_by_state` | §11 |
| `deploy/docker/scheduler.py` | `last_backup_exit` 参与健康判定 | F-40 |
| `tests/test_collect_snapshot_labels.py` | 新增 19 项 | F-39 |
| `tests/test_batch_e.py` | raw 还原 2 项 | F-41 |
| `tests/test_daily_no_force.py` | 同日修订 3 项 | F-30 |
| `.dockerignore` | 增 `.hashtmp/`、`.venv*/` | 镜像卫生 |

git：`git version 2.56.0.windows.4.niugit`，HEAD `5bef373`，工作树改动未提交（按纪律不 commit）。

## 18. 新发现缺陷

| 编号 | 级别 | 描述 | 状态 |
| --- | --- | --- | --- |
| F-42 | P1 | 21:30 窗口披露未完成时，快照标签=今日、值仍为昨日 → `date_shift_suspected` 411 行 → date_issue 6.61% > 5% → `validation_date_alignment` 阻断发布。canonical 未被写错，但窗口会长期失败 | **OPEN**（需决策 A/B/C，见 next_phase_plan） |
| F-43 | P2 | `input_digests` 的 nav 摘要只取 nav_as_of 当日，但 `universe.covered` 会随当日新增行变化 → 同日多次运行可能因 2 行差异重发（boards 相同）。B2 的重发有真实数据依据，但"多少行差异算实质"没有阈值 | **OPEN（观察）** |
| F-44 | P2 | 删除来源行后 `fund_metric` 残留：213907 的 9 行指标（computed_at 21:04:06）在 nav 行删除后仍存在（metrics 阶段 `skipped_no_nav` 不清理旧行） | **OPEN** |
| F-41 | P1 | restore 不还原 raw.tar.gz（rc29 实测 `raw_files=null`） | **FIXED**（rc30 实测 930 文件） |
| F-40 | P1 | 备份不一致无重试/无失败语义 | **FIXED**（重试 + invalid + rc=1 + 健康判定） |

## 19. 剩余风险

1. **F-42**：21:30 窗口在披露未完成时被门禁阻断 → 第五阶段"6 窗口"验收可能长期无法完成；需在"改判据/改窗口/接受 21:30 只做采集不做发布"之间决策。
2. **F-10**：生产 8,051 个净值 raw 引用没有对应文件；raw.tar.gz 只是幸存部分，历史证据不可重建。
3. **F-29**：7.77GB DB 的 sha256 在 Windows bind mount 上约 13 分钟，维护窗口必须计入。
4. **F-44**：关闭来源后指标残留，可能让"已撤源"的基金仍带旧指标（当前被池语义挡住，但缺硬约束）。
5. **F-21**：Docker Desktop 随用户登录启动，真正无人值守仍需 Windows 服务或 WSL2 systemd（DEFERRED）。
6. 三连平盘基金（约 1,043 只）仍有产生"日期存在、实际未披露"行的理论可能，由 `validation_date_alignment` + `provenance_integrity` 兜底。

## 20. 最终结论

- **Date Integrity：PASS**（已知错误日期不会进入 canonical；混合披露不整批误写；样本不足不默认接受；历史正式净值不被低可信观测覆盖；门禁保持检出能力；原始响应与判定过程可追溯）。残留为 F-42 的可用性问题与三连平盘的理论风险，均已如实记录。
- **Backup & Restore：PASS**（raw63 被正确标记为无效且不可被 latest/prune/restore 采用；新含 raw 状态包 verify + restore 实测通过 364s、raw 930 文件、startable；生产 raw 缺失如实记录）。
- **Production Readiness：NO-GO**（G1 1/6 窗口、0/3 交易日；G6/G7 PARTIAL；0052 未获生产批准；F-42 未决策）。
- **Production Deployment：NOT_AUTHORIZED**（本轮生产变更 0）。
- **Source Integration：PARTIAL**（DJ-03 仅 1 只真实增量、EID 仅裁判通道、TX-01 容灾价值已量化但未接入、影子仅 1 个真实交易日）。

**回答 §二十 的 23 问**

1. F-39 是否通过混合披露反例？**通过**（19 项测试含 10/30/50/70/90% 混合与三连平盘；混合披露判 ambiguous 整批不写）。
2. 是否仍存在批量改写日期造成污染的风险？**没有整批改写路径**（代码不再"整批改成上一交易日"），残留是三连平盘的逐只误写可能。
3. 样本不足与连续同值如何处理？样本 < 50 → `insufficient_sample` 不写；连续同值 → `ambiguous_mixed_disclosure` 不写（平盘但已披露的两字段都命中参照，仍写）。
4. 生产是否已有日期污染？**无确认、无疑似**（§4）。
5. F-37 是否在保持正式门禁前提正确选有效日？**是**（exact_date 91.18% 仍是唯一 90% 门禁；eligible 只用于选日）。
6. F-30 第一层是否阻止同日真实修订？**不会**（`same_day_revisions` 强制不跳过；A2 的 skip 是"无新数据"）。
7. raw63 是否被正确阻止/标记/处理？**是**（invalid + FAILED + rc=1 + latest/prune/restore 排除 + 健康不健康）。
8. 新含 raw 状态包是否实际恢复成功？**是**（364s、raw 930 文件 / 90,412,050B、startable）。
9. 最终候选？`fundana:1.0.2.1-rc30` / `sha256:b3f15ad8d4506d649bc40f9f475f11036b31d614f21766cdfd7399f919b7a178`。
10. 镜像完整回归通过？**通过**（1,266 / skipped 12 / passed 1,254 / 0 fail）。
11. 0052 真实职责？**缺口证据字段**（evidence_level/next_check_at/recheck_reason），不涉及多源观测表。
12. 候选是否通过真实 0050 副本端到端？**通过**（场景 A：0050→0052、gen97、skip、verify ok、9 接口 200）。
13. 第五阶段自然窗口进度？**1/6 窗口、0/3 交易日**。
14. G1–G8？G2/G3/G4/G5 PASS；G6/G7 PARTIAL；G1 FAIL；G8 PENDING。
15. 是否具备提交生产升级申请条件？**不具备**（G1/G6/G7）。
16. 是否存在未授权生产变更？**无**（0）。
17. 缺口真实数量？open 2,096（1,486/471/139）；reclass 口径 due 215、not_due 510、not_expected 1,362（2,087 条快照）。
18. DJ-03 可安全贡献多少净值候选？**1 只 / 508 行**（213907）；其余 4 只 1.0000 单行不可用。
19. EID 新增不可变证据？**293 条**（273 历史 + 20 本轮），value 205 / date_only 52 / no_record 36。
20. TX-01 容灾能力？350 只样本中 **202 只**同日一致（screening 200/200），p50 142ms；当日缺口补不上。
21. 影子真实运行几个交易日？**1 天**。
22. 哪些源可提交正式接入申请？**DJ-03（现有渠道增强，仅 213907 一类）可提交**；EID-01 可提交"裁判通道"申请；TX-01 可提交"容灾"申请（需先完成隔离融合与开关）；TX-03/TX-02 不申请。
23. 下一阶段三项最重要任务？①F-42 决策并让 21:30 窗口可正常完成 ②完成 3 个连续交易日验收（G1）③0052 迁移审批 + 维护窗口执行（含 F-29 时间预算与回滚演练）。

---

## 21. 口径校正与历史结论处置（用户 §十六 28 项逐条）

| # | 要求 | 本轮处置 |
| --- | --- | --- |
| 1 | 7,771/8,742 = 88.89% 不是 88.96% | 本轮报告不再使用 88.96%；rc25 时代该数属算术错误，正确值 88.89%（7,771÷8,742）。本轮场景 A 的 88.98% 是另一个快照（7,779/8,742），已注明来源 |
| 2 | 12-09 的 7,771 条含 F-39 幻影行，不能当修复后覆盖 | 已作废；修复后 12-09 覆盖只引用 rc30 场景 A 的**已披露行**（20:07 实时 written 4,157） |
| 3 | rc27 的 7,553/8,228 = 91.80% 需注明隔离快照 | 引用时统一标「rc27 隔离回放」，不与生产 91.18% 混用 |
| 4 | 1,238 宿主与 1,234 rc26 镜像分开统计 | 本轮统一：宿主 1,266 / skipped 11 / passed 1,255；rc30 镜像 1,266 / skipped 12 / passed 1,254；rc29 单独记 1,264 |
| 5 | 运行数 ≠ 非跳过通过数 | 全部按 collected / ran / passed / skipped / failed / errors 六项写 |
| 6 | rc26 回归不得当 rc27 最终验收 | 最终候选验收只用 rc30 自身镜像内回归 |
| 7 | F-38 根因修复后与 G3/G6/G7 一致 | G7 的 PARTIAL 只归因 F-42 与 F-44，不再引用 F-38 |
| 8 | raw63 的 consistent=false 必须进主要结论 | 已进 §8.1、§19 风险 1，并作为 Backup & Restore 判定的依据之一 |
| 9 | raw63 是否实际完成 restore | **没有**。它是错配体，按 F-40 语义被标为无效恢复点；真实 restore 验收用的是 rc30 修复后的一致备份（930 文件 / 90.4MB / 364s） |
| 10 | 36 项 FIXED 不得重复含 F-21 | 矩阵改为 44 项：FIXED 37 / OPEN 4 / BY-DESIGN 1 / BY-ROOT-CAUSE 1 / DEFERRED 1；F-21 只出现一次 |
| 11 | F-38 属 F-39 症状，不得算两个成果 | F-38 记 BY-ROOT-CAUSE，不计入 FIXED |
| 12 | F-30 第一层新实现与历史关闭记录分开 | 矩阵保留 F-30 历史行；Stage 6.4 段单列「同日修订不误跳」三态 |
| 13 | 0052 职责与表数量差异 | §9：只加 evidence_level / next_check_at / recheck_reason + 一个索引；表数 75 = 用户 73 + sqlite 内部 2 |
| 14 | 两套 gap_reclass 注明版本/快照/规则/时间 | §15：集合 A（09:30，iso62，旧 weekly 规则）vs 集合 B（14:10，weekly 规则修订后） |
| 15 | 核查 due_now=2096 与 due=765 | 旧 due_now 只看 next_attempt_at（全 NULL）→ 把全部未解决当到期；已修为状态口径并加测试 |
| 16 | 旧 verdicts 的 +5 只 / +0.06pp 标为历史 | 保留在 stage6 与 stage63 段；stage64 不引用该结论 |
| 17 | 蛋卷实际仅 1 只有明确单位净值候选 | §16 明写：只有 213907（508 行）；其余 4 只 1.0000 单行不计 |
| 18 | 生产新增供应商净值为 0 时必须显示 0 | 生产变更 0；未写入任何新供应商净值 |
| 19 | shadow_only=11 不等于 11 只可回补 | 明写：shadow_only 只表示备用源有值、canonical 无值，是否可回补需另证 |
| 20 | EID 200 历史与本轮请求/导入/落库分开 | §16：历史 199 只（127 value）；导入 273 文件；本轮新采 20 条；落库合计 293 |
| 21 | 商业渠道无指定日期数据 ≠ 正式未披露 | TX-01 结论措辞已改为「备用也没有当日值」，不作「未披露」断言 |
| 22 | 标题时间/更新时间/证据时间一致 | 报告头写 2026-12-09 21:20，正文各节标注取证时点（19:14 / 20:09 / 21:09） |
| 23 | 复现命令用正确版本 | 统一 rc30；rc29 只作为 F-41 反例 |
| 24 | 旧 snapshot_lag 方案移至历史 | 不再作为必做项；F-42 走 A/B/C 决策，不靠新增分类降异常率 |
| 25 | 第五阶段验收可与隔离开发并行，但必须是升级前置 | §13：G1 是升级硬前置，B 轨不阻塞它 |
| 26 | gen94 的发布日期、重算日期与 12-04/12-07 描述 | gen94 发布于 2026-12-08 13:28，nav_as_of = **2026-12-07**；隔离重算的有效日也是 12-07；12-04 是 gen93 的净值日 |
| 27 | 483 / 514 新基金统计的实际集合 | 514 = business_date 2026-12-08 的 `discovered_today`（estab 全 NULL、first_seen 全 12-08，其中 275 有当日净值）；483 是 rc25 时代旧统计，作废 |
| 28 | 生产生效状态按真实运行版本记录 | 三态表生产列全为 ✗（生产 rc13，schema 0050） |
