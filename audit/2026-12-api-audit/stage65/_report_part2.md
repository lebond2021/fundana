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
