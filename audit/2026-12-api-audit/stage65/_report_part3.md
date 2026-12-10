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
