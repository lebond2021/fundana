# Stage 6.5 之后的下一阶段实施方案（stage6_next_phase_plan）

生成：2026-12-10 09:00（Asia/Shanghai）｜基于 Stage 6.5 实际执行结果｜最终候选 `fundana:1.0.2.2-rc34` / image id `sha256:f1cb8da62d5c3ddbe743c3efef6bcd091920bf8864c46260c5e3feda8523760c`
历史版本：Stage 6.4 版（2026-12-09 21:20）已被本文件取代；更早版本只作历史记录。

**范围声明**：本文件只列**实际未完成**的事项。已完成项见 `stage6_audit_report.md`（Stage 6.5）与 `findings_closure_matrix.md`，此处不重复叙述"成果"。

---

## 1. 真实基线（2026-12-10 08:02 只读复核）

| 项 | 值 |
| --- | --- |
| 生产镜像 | `fundana:1.0.2`（= rc13）`sha256:83446bf2…`；两容器 Up 24h+，RestartCount 0 |
| schema | `0050_publication_recovery.sql`（75 表；0051–0055 未迁移） |
| generation | 96 `25b882d696c04f74851e5d525a0e75fa` |
| nav = metric | 2026-12-08 |
| 池 / 覆盖 | 8,228 / 7,502 = 91.18% |
| 自然窗口 | **3 个已发生：12-09 07:30 通过 / 12-09 21:30 failed / 12-10 07:30 skipped**；连续合格交易日 **0/3** |
| 生产停滞 | 12-09 净值 7,815 行（89.40% 全量分母）仍在库里，但**不构成有效净值日** → 自 12-08 后无新发布 |
| 生产 index 阶段 | `ok=false`，`chinabond: name 'raw_origin' is not defined`（F-31，rc13 独有） |
| 最终候选 | rc34；宿主 1,319 / skipped 12 / OK（132.1s）；镜像内 1,319 / skipped 12 / OK（180.4s） |
| 生产变更数量 | **0**（未迁移、未切镜像、未改配置、未写新源数据） |

---

## 2. P0：故障修复升级申请（唯一阻塞项）

### 2.1 十项必备条件的当前状态（m11498 §14.2）

| # | 条件 | 状态 | 证据 |
| --- | --- | --- | --- |
| 1 | 根因明确 | ✅ | F-37 双层根因：有效日分母口径 + 缺日期下界；事故轮与 12-10 窗口同源 |
| 2 | 候选能重放并修复 | ✅ | 真实 21:30 B1 响应重放：选 12-09、历史指标零改写 |
| 3 | 不降门禁 | ✅ | 90% / 5% 未动；`date_evidence` 只新增告警线与 0.85 阻断线（标定依据 0.3032 实测） |
| 4 | 日期安全 | ⚠️ 部分 | 未来标签拒写、更旧日期拒绝；`flat_unproven` 仍写库（标为未证实，不冒充已证实） |
| 5 | 不污染历史指标 | ✅ | 重放后 12-04 / 12-08 指标行数不变；F-44 归档再重算 |
| 6 | 迁移与镜像回归 | ✅ | 0050→0055 隔离一次通过（1.1s 级）；宿主/镜像内全量回归均 0 失败 |
| 7 | 完整备份恢复 | ✅ 见报告 §11 | 交叠被拒 + 错配注入被识别 + rc34 复证 restore 8,293 文件 + 8 接口 200；raw 侧待二.1 |
| 8 | 部署与回滚路径明确 | ⚠️ 部分 | 步骤已知，3 小时窗口预算需按本轮实测重估 |
| 9 | 候选范围收敛 | ✅ | 只含 F-31/F-37/F-39/F-42/F-44/F-45 + 融合层 + 迁移 0051–0055 |
| 10 | 用户明确批准 | ❌ | 未批准 |

**结论**：满足前 9 条中的 7 条 + 2 条部分，卡在 #10。对外表述：**具备提交故障修复升级申请的条件（PARTIAL → 待批准）**，但不得写成"已授权部署"。

### 2.2 待用户裁决的 5 项

| ID | 事项 | 建议 |
| --- | --- | --- |
| D-1 | 是否批准 rc34 作为故障修复升级（schema 0050→0055 + 镜像切换） | 建议批准；不批准则生产将继续每窗口 skip，覆盖率与新发布长期停滞 |
| D-2 | 维护窗口时长与具体时段 | 建议 ≥180 分钟，且必须包含"停写 → 状态包 → 校验 → 迁移 → API 验证 → scheduler 启动 → 回滚截止点" |
| D-3 | 日常备份是否加 `--include-raw`（体积 7.86GB vs 7.77GB，恢复多一步解包） | 见报告 §11.3 实测；建议**加**，但先确认外置目标容量 |
| D-4 | 备份外置目标（磁盘/NAS 路径） | 待用户提供；本轮不擅自选 |
| D-5 | 是否同意"连续三个真实交易日"从升级后重新起算（G1 原失败保留） | 建议同意；否则 G1 永远无法达成 |

---

## 3. P1：部署执行方案（批准后）

1. **锁镜像**：`docker image inspect fundana:1.0.2.2-rc34 --format '{{.Id}}'` 必须等于 `sha256:f1cb8da6...`；`docker run --rm … python -c "import fundana; print(fundana.__version__)"` 与 LABEL 一致。
2. **确认历史发布可读**：在 API 容器内 `GET /api/v1/publications/current` 与 `/api/v1/report/current` 均 200，且 publication_id = gen96。
3. **停写**：`docker compose stop scheduler` → 等心跳 `last_run_at` 稳定 → 确认无 CLI/一次性容器在跑（`docker ps` + `daily_lock` 无 holder）。**只停 scheduler 不算停写**。
4. **状态包**：`python -m fundana backup --out <外置> --label pre-1.0.2.2 --include-raw --protect`，要求 `valid=true`、`verify ok`、DB/reports/pointer/state 同代、`out_inside_production_volume=false`。
5. **迁移**：`python -m fundana bootstrap --migrate`（在 API 容器内，先 `stop` API？—— 用一次性容器挂同一卷更安全）；必须记录 applied 列表 = 0051–0055 且 `schema_migration` 最后一行 = 0055。
6. **切换镜像**：`FUNDANA_IMAGE=fundana:1.0.2.2-rc34 docker compose up -d api`（先 API）→ 健康检查 → 再 `scheduler`。
7. **首轮无 force daily**：`docker exec fundana-api python -m fundana daily`（不带 `--force`、`--source manual`），要求 status ∈ {ok, controlled_skip, deferred_pending_disclosure}；若 controlled_skip 必须能指出业务原因。
8. **回滚触发条件**：迁移后 API 5xx、`verify --db` 失败、首轮 daily 出现 `date_evidence`/覆盖率异常、或 60 分钟内未完成步骤 5–7 → 走状态包恢复（见 §5）。

---

## 4. P1：部署后的三交易日验收（重新起算）

| 检查 | 判据 |
| --- | --- |
| 自动调度 | 07:30 与 21:30 均由 scheduler 触发（trigger=auto），无人工执行 |
| 有效净值日 | 单调前进，不得回退；同日合法修订允许但需在报告里标明 |
| 发布能力 | 至少一次不带 `--force` 的端到端发布 |
| 门禁 | 读本轮 `validation_batch` / `context_id`；无 `as_of_mismatch` |
| 指标 | `metric_input_integrity` 无 block；`metric_consistency` 不产生意外归档 |
| 备份 | 每日 `valid=true`，`health/daily` 的 backup 判据 ok |
| 一致性 | `verify --db` ok，pointer/state/DB 三方同代 |
| 告警 | 新增"连续无新有效净值日""长期无新成功发布"两条指标，部署后观察 3 天 |

## 5. P1：回滚方案（分层）

| 层 | 手段 | 代价 | 触发条件 |
| --- | --- | --- | --- |
| L1 应用回退 | 切回 `fundana:1.0.2`（rc13） | **禁止**在 0055 schema 上写：旧镜像缺 `date_evidence`/`fusion_event` 语义，且 F-31 仍在 | 仅"未迁移前的镜像回退" |
| L2 状态包恢复 | `fundana backup --restore <pre-1.0.2.2>` 到新卷 → 切 volume → 启动 API/scheduler | 数据回到备份点，之后的新发布丢失（需重放）；恢复实测见报告 §11 | 迁移失败/首轮 daily 数据异常/verify 失败 |
| L3 向前重发 | `fundana republish --run-id <旧>` | 新 generation，**不等于**归档 revision 恢复 | 仅指针/产物损坏且 DB 完好 |

**禁止**：直接改 `generation`、删 `publication` 行、只改符号链接。

---

## 6. P2：多源接入申请（逐个提交，不必等齐）

| 源 | 申请角色 | 前置条件 | 状态 |
| --- | --- | --- | --- |
| **DJ-03** | 历史/缺口回补（先影子 30 天） | 508 行融合 + 撤源 + 幂等已完成；仍需"按缺口队列分层抽样 200 只"的实际回补率 | 可提交 **PILOT** |
| **TX-01** | 当日容灾备用（主源缺失时补当日） | S1–S7 隔离闭环已完成；真实同日冲突 0、旧值滞后 0（40 只样本） | 可提交 **容灾试点** |
| **TX-03** | 长历史容灾 | 46 个历史缺口回补 0（伪缺口为主） | 暂不提交 |
| **EID-01** | 官方裁判证据（不写 canonical） | http-only、无披露时刻、无记录≠未披露；证据落库幂等已验 | 可提交 **证据级** |
| TX-02 | — | 与 TX-01 同上游 | 不提交 |
| EM-03 | — | 用户冻结 | 不提交 |

**统一前置**：任何源进 canonical 之前必须先完成 F-44（已实现）+ 影子 compare 闭环（已完成双目标日）+ 开关/禁用/回滚（`retract_source` + `fusion_event` 已具备）。

## 7. P2：影子运行（重新定义验收）

- 交易日统计口径：①有运行记录 ②完整采集通过 ③比较闭环通过 ④各源完成 ⑤连续合格。当前：①1 个（12-10 08:13 双目标日那轮）②1 ③1 ④TX/DJ/EID 各有完成记录 ⑤0。
- 现有 1 个 ledgered 交易日保留为"运行证据"，**不构成 5 日验收**。
- 需要用户批准安装长期运行环境（宿主计划任务或独立容器 + 独立库 + 独立 raw）；未批准前只能手工触发。

## 8. P2：暂缓项（不进本轮）

F-29 哈希性能（7.77GB ≈ 13 分钟）、F-21 无人值守（Docker Desktop 随登录）、F-08 完整历史 PIT、EM-03、自建估值、策略参数搜索。**保留事实**：策略有效性仍未过 IC 置信区间与 DSR，工程可靠性不等于预测有效性。

## 9. 退出条件

- 本轮（Stage 6.5）退出：四份文档 + 22 问 + 8 判定交付 → 已达成（本文件即其一）。
- 下一轮退出：D-1 批准并完成部署 + 三交易日验收通过 → 第五阶段核心可靠性建设正式结束，回到多数据源接入主线（EID 官方校验优先、TX 历史回补次之）。
