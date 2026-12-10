# 第五阶段实施计划（stage5_implementation_plan.md）

> 依据：m04639（第五阶段任务书）+ 第四阶段六份报告。
> 本文是**最终任务与依赖顺序**，不是进度报告；每项的当前状态见 `stage5_repair_report.md` 与 `findings_closure_matrix.md`。
> 冻结项（本轮不动）：EM-03 盘中估值、自建估值、额外场内行情、新增外部数据源、榜单策略改造、与已确认缺陷无关的重构。

## 0. 批次与依赖

```
批0 生产数据保护（证据冻结 + 卷外备份方案 + 恢复演练）
  └─> 批A 运行上下文与发布门禁（F-01 F-02 F-03 F-11 F-19）
        ├─> 批B 筛选正确性（F-07 F-12 F-15）
        ├─> 批C 池/覆盖率/缺口（F-04 F-05 F-06 F-16）
        │     └─> 批D 历史指标与溯源（F-08 F-10）
        └─> 批E 运维/备份/恢复（F-09 F-13 F-14 F-17 F-20）
```

依赖理由：

1. **批0 先行**，因为后面每一批都要在"能被证明可恢复"的前提下动库。
2. **A 批先行于 B/C/D**：`run_context_v2`（context_id）与 `validation_batch` 是后续所有门禁、覆盖率、PIT 的证据定位方式；B/C 的新检查都要挂在"本轮"上，没有 A 就只能继续按业务日猜。
3. **B 与 C 可并行**（B 改阈值与空榜判定，C 改池口径与缺口发现），但都必须在 A 的迁移之上。
4. **D 依赖 C**：PIT 要用"当时基金池 + 当时生命周期"，而池语义正是 C 改的。
5. **E 最后**：备份要包含 A 批新增的表与 C 批新增的池字段；`verify --db` 要用 A 批的 `context_id` 做联合校验。

## 1. 批0：生产数据保护

| # | 任务 | 依赖 | 验收证据 |
|---|---|---|---|
| 0.1 | 冻结 Gen 94 证据（run_context / universe_scope / screen_run / publication / publication_attempt / revision） | 无 | 只读快照文件 + 行数 + hash |
| 0.2 | 判定这些记录是否已被后续运行覆盖 | 0.1 | 明确写"已覆盖/未覆盖"，已覆盖则标记不可恢复，不伪造 |
| 0.3 | 卷外一致性备份方案（`fundana backup`） | 无 | manifest + sha256 + quick_check |
| 0.4 | 备份目标在生产卷之外 | 0.3 | `out_inside_production_volume=false` |
| 0.5 | 校验大小 / SHA256 / 库完整性 / reports 一致性 | 0.3 | `backup --verify` 输出 |
| 0.6 | 隔离环境实际恢复 | 0.3 | 恢复耗时 + 可启动时间 + 恢复点数据日期 |
| 0.7 | 暂停容器 / 写宿主 / 改生产配置 → 先报后做 | — | 待用户批准清单 |

## 2. 批A：运行上下文与发布门禁

| # | 问题 | 实施 | 验收 |
|---|---|---|---|
| A1 | F-01 校验记录归属 | 新增 `validation_batch`（batch_id / run_id / screen_run_id / business_date / nav_as_of / kind / status / rows）；`check_daily`/`check_sample`/`check_period_returns` 全部落批次；gate 只按本轮 `batch_for_run` 取数 | 同日多轮时 gate 只读本轮；缺批次 → block 而不是默认 PASS |
| A2 | F-02 soft 吞日期异常 | 判定顺序改为「先定日期归属，再做数值容差」；新增 `date_class` 九分类 | 回放 17,062 条，3,136 soft 与 3,130 疑似错位逐条重分类 |
| A3 | F-19 同源/跨源统计 | `pair_kind` 按供应商推导；`_check_id` 含 batch_id；`check_sample` 先 DELETE 本批；missing 单独统计；legacy 显式归类 | 蛋卷失败降级 em_lsjz 判为同源；重跑不双计；legacy 不进分母 |
| A4 | F-03 快照不可变 | 0046：`run_context_v2` + `universe_scope_v2` + `publication.context_id`；runcontext 改 append-only，按 context_id 精确读 | 重放 S1～S8；已发布上下文不被后续运行覆盖 |
| A5 | F-11 并发互斥 | `fundana/lock.py`（DB 锁 + 心跳 + 过期接管 + 事件表） | 多进程/重启/僵尸/长任务六场景 |

## 3. 批B：筛选正确性

| # | 问题 | 实施 | 验收 |
|---|---|---|---|
| B1 | F-07 阈值可用性 | 拆 REQUIRED（7 键）/ METADATA（4 键）/ OPTIONAL；`threshold_availability`；`dynamic_gate` 不再 k-of-n 吞缺失维；`resolve_batch_id` 按 config_hash 分批次；0047 落 `freeze_status` | 全 NULL / 部分 NULL / 低样本 / 计算失败 / 配置变更 / 同日多轮 / 毒化批次 七种场景 |
| B2 | F-12 空榜盲区 | guard 只对**正式榜**判空，formal_total==0 无条件 `emptycheck.classify(formal_only=True)` | S4/S5 变 block；合法空榜仍 pass；guard→gate→commit 全链 |

## 4. 批C：池、覆盖率、缺口

| # | 问题 | 实施 | 验收 |
|---|---|---|---|
| C1 | F-04 双口径 | 三池（monitor / should_disclose / screening）+ 90% 只作用于 should_disclose；health 与 gate 同一函数 | 两口径冲突 → warn 并给两值 |
| C2 | F-05 unknown_lifecycle | 新增状态，**计入应披露分母**并单列统计 + 冲突码 | 236 只不再静默消失 |
| C3 | F-06 缺口发现 | `discover_gaps` 三类扫描（当天缺失 / 历史单日 / 从未有净值）+ 优先级 + 退避 + gave_up 仍算未解决 | 90% 覆盖下仍能发现单只缺口；gave_up 不被当已解决 |
| C4 | F-16 健康页 | `_nav_block` 改用发布上下文 + 三池字段 + 冲突升级 | 同一分母、同一函数 |

## 5. 批D：历史指标与溯源

| # | 问题 | 实施 | 验收 |
|---|---|---|---|
| D1 | F-08 PIT | 审计 `fund_metric_daily` 可用性；区分"真实历史快照"与"事后重算" | 历史日筛选不用未来信息；重算结果显式标注 |
| D2 | F-10 raw 缺失 | 0049 `raw_evidence_gap` + `raw_refetch_log`；巡检 + 合法重取（新 sha / 新时间） | `last_status=ok` 但无对象 → 标记缺失；重取不冒充原始响应 |

## 6. 批E：运维、备份、恢复

| # | 问题 | 实施 | 验收 |
|---|---|---|---|
| E1 | F-09 备份 | `fundana backup`（卷外 + 7 日/4 周 + 校验 + 恢复）+ scheduler 自动备份 + 健康判据 | 真实恢复演练；备份断档 → 容器不健康 |
| E2 | F-13 联合校验 | `verify --db`：指针→revision→validated→state→DB 五方比对 | 指针错位/代号不符/榜数不符都能发现 |
| E3 | F-14 向前重发 | 0050 `publication_recovery`；重发前后历史指纹比对 | 删行/改号/重用号被拒；drift 显式记录 |
| E4 | F-17 镜像卫生 | OCI labels + `.dockerignore` 收紧 + 构建期 `hygiene.py` 门禁 | 镜像内无 .env / audit / 密钥；凭据专项核查 |
| E5 | F-20 跨源覆盖 | `coverage_alarm` 独立样本覆盖告警 | 长期无独立样本 → warn（不改 require_cross_source） |

## 7. 测试矩阵（对应用户第九节 18 条）

| # | 用户要求 | 落点 |
|---|---|---|
| 1 | 同日多次运行历史快照不变 | `tests/test_run_snapshot.py`（S1/S2/S3） |
| 2 | 成功轮后失败轮，已发布上下文完整 | `test_run_snapshot.py`（S3/S7） |
| 3 | 并发不混搭 | `test_run_snapshot.py`（S6）+ `test_daily_lock.py` |
| 4 | 门禁只读本轮批次 | `test_validation_batch.py` |
| 5 | 日期异常不被 soft 吞 | `test_validation_batch.py`（A2 回放） |
| 6 | 同源降级不算跨源 | `test_validation_batch.py`（A3） |
| 7 | legacy/未知日期不算同日 PASS | `test_validation_batch.py` |
| 8 | 全 NULL / 部分 NULL / 低样本阈值 | `test_batch_b.py` |
| 9 | 非正式榜不掩盖正式失败 | `test_batch_b.py` |
| 10 | 新基金/最新缺失进入回补 | `test_batch_c.py` |
| 11 | 缺口不因池排除消失 | `test_batch_c.py` |
| 12 | 历史指标不用未来信息 | `test_batch_d.py` |
| 13 | raw 缺失不被伪装正常 | `test_batch_d.py` |
| 14 | 卷外独立恢复 | `test_batch_e.py` + 真实演练 |
| 15 | 错误指针被联合校验发现 | `test_batch_e.py`（VerifyDbTest） |
| 16 | 完整现有回归 | `unittest discover -s tests -t .` |
| 17 | Gen 94 事故数据隔离回放 | `stage5/replay_gen94.py` |
| 18 | 不带 --force 的正常分支 | `test_daily_no_force.py` |

## 8. 交付物

`stage5_implementation_plan.md`（本文）、`stage5_repair_report.md`、`stage5_migration_validation.md`、`stage5_regression_report.md`、`stage5_backup_restore_report.md`、`stage5_production_readiness.md`、`findings_closure_matrix.md`。

## 9. 未决与边界

- 生产迁移、镜像切换、配置变更、手工改发布指针、强制重发：**均需用户单独批准**，本阶段只做到"可部署、可验收、可回滚"。
- 自然调度与连续三个交易日验收：部署后按真实记录补，未发生的窗口标 PENDING。
- `require_cross_source` 保持现状（已批准配置），只加告警不改门禁。
