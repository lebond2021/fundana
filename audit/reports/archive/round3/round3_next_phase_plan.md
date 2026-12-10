# 后续任务计划（第四阶段输出）

原则：先修「让已通过结论不成立」的东西，再修「数字不好看」的东西；不新增数据源、不接 EM-03、不做估值（继续冻结）；每批都有可复现验收线，不靠人工补跑证明。

## 批次 A：门禁与运行快照（必须最先做）

| ID | 任务 | 改动 | 验收标准 | 风险 |
|---|---|---|---|---|
| A1 | 修跨源门禁日期错位（F-01） | `publish/gate.py:491` 改用 `screen_run.business_date`；当日无记录时降级 warn 并写明原因 | 隔离库构造「当日 17,062 行 + nav_as_of 落后一日」→ gate 必须读取当日行；新增 2 项回归 | 修好后 gen 94 那次发布的校验结论会变（可能由 pass 变 block），需重跑或重发 |
| A2 | 修 soft 吞 date_shift（F-02） | `validate/cross.py:195-205` 调整分支顺序；soft 仅限「同日 + 数值在中间带」 | 重放 12-08 数据：`date_issue` 由 1.60% 变约 **37.56%**，`validation_date_alignment` 必须 block；新增 3 项回归 | 门禁会开始真的拦发布，需同步准备数据侧修复（见 A4/B 批） |
| A3 | run_context 不可变迁移（F-03） | 新增 `0046_run_context_immutable.sql`：`context_id` 主键 + `status` + `superseded_by`；`universe_scope_v2(context_id,fcode)`；改 `runcontext.build/build_scope/link_screen_run/record_metric_as_of/latest/load_by_run`；`ops_health` 读 `latest_published()`；`daily.py:188` 去掉 `or nav_date` 回退 | 重跑隔离 S1–S8：历史行不变、按 run_id 可查、`latest_published` 不返回失败/未完成轮；全量回归 ≥900 项 | DDL 迁移 + 双写一个周期；需一次生产迁移窗口 |
| A4 | 统一有效净值日口径（F-04） | 二选一（见决策 D1）：全活跃 90%，或池口径 + gate 双口径告警 | `health/daily.nav` 与 gate 使用同一口径；冲突时 status=warn；回归覆盖两口径 | 若选全活跃 90%，12-07 会被判无效，需要重发或接受回退到 12-04 |
| A5 | daily 并发互斥（F-11） | run 表加唯一约束（同 mode 单 running）+ 文件锁；冲突时 controlled_skip | 并发启动两个 daily → 第二个立刻 controlled_skip 且不写上下文；回归 +2 | 需处理历史遗留 running 行 |

**A 批完成前，不应把「跨源校验通过」「发布快照可审计」写进任何对外结论。**

## 批次 B：数据质量

| ID | 任务 | 验收标准 |
|---|---|---|
| B1 | `estab_date` 缺失基金处理（F-05）：新增 `unknown_lifecycle` 状态，计入分母；补 estab（目录/公告源） | 12-09 模拟：`no_nav_never` 不因 `estab=NULL` 直接成立；覆盖率分母含 unknown_lifecycle；数字可解释 |
| B2 | 缺口发现改为「按基金维度」（F-06）：最新日缺失即入队；新基金以 `first_seen` 为锚 | 构造「1 只缺最新日」→ 必须入队并被 consume；491 对缺口能被发现 |
| B3 | 阈值可用性判定（F-07）：只看 7 个 enter 键；缺维必须阻断或 gate 记录；补 `MIN_GLOBAL_N` | 7 键全 NULL/n=100 → `usable=False`；缺 fee → 该维不再被 k=5 静默吞 |
| B4 | PIT 方案 A（F-08）：screener 切 `fund_metric_daily`，补列/索引，`_load_candidates` 按 as_of 取 | 取 `as_of=2026-11-20` 时返回的行全部 `end_date<=as_of`；历史回放与当日回放结果一致 |

## 批次 C：运维与备份

| ID | 任务 | 验收标准 |
|---|---|---|
| C1 | 备份出卷 + 定时（F-09）：写宿主目录/对象存储；每日 + 发布前各一次；保留 N 份 | 模拟卷删除后可从宿主备份 71s 内恢复；备份时间/大小/校验和进健康页 |
| C2 | raw 存在性巡检（F-10）：`last_status=ok` 但无 blob → 降级并重取 | 5,272 行逐步清零；巡检结果进 health |
| C3 | `verify --db`（F-13）：调 `guard.verify_committed` | 演练 A（只改指针）→ `verify` 必须失败 |
| C4 | R3 正式预案（F-14）：默认「向前重发」，指针回退仅止血且必须 guard 验收 | 隔离库完整演练一次「重发 → guard ok → 榜单与 revision 一致」 |
| C5 | health 双口径告警（F-16） | 冲突时 `nav.status=warn` 并给出两口径数值 |
| C6 | guard 空榜盲区（F-12）：正式榜为 0 无条件 classify | S4/S5 重跑必须 `ok=False` |

## 批次 D：可延后 / 记录

F-15（freeze_skipped 落库、config_hash、batch_id）、F-17（镜像 labels/卫生）、F-19（pair_kind/legacy 字段）、F-20（require_cross_source）、F-21（无人登录）、F-22、F-23、文档同步（已完成 §10 校正）。

## 需要你决策的 7 件事

| # | 决策点 | 选项 | 影响 |
|---|---|---|---|
| D1 | 有效净值日唯一口径 | (a) 全活跃 90%（严格，12-07 判无效）(b) 池口径 90% + 冲突告警（宽松，保留现状） | 决定 A4 方向，也决定 12-07 那次发布是否算「合规」 |
| D2 | 是否执行 0046 迁移 | (a) 立即做 (b) 先只加 status 列止血 (c) 暂不做 | 决定 F-03 是否关闭；不做则同日多轮仍会覆盖 |
| D3 | `estab` 缺失基金 | (a) 新增 unknown_lifecycle 进分母 (b) 保持现状 no_nav_never | 决定覆盖率数字是否会「变难看」但更真实 |
| D4 | 门禁修好后是否重跑 gen 94 | (a) 修完重发一次（新 generation）(b) 只补校验记录不改发布 | (a) 会改变对外可见的榜单代次 |
| D5 | R3 预案 | (a) 向前重发（推荐）(b) E2 改 generation 号 (c) E3 删除 | 决定回滚 runbook 写法 |
| D6 | 备份目标与频率 | 宿主目录 / 外部对象存储；每日 / 每轮发布前；保留份数 | 决定 C1 实现与磁盘占用（单份约 7.4GB） |
| D7 | 镜像回退是否保留 | (a) 修 1.0.0 的 raw 兼容 (b) 放弃镜像回退，只保留向前重发 | 决定是否还要维护双版本兼容 |

## 顺序与估算

```
A1 → A2 →（同时）A5 → A3 → A4 → 隔离回归 ≥900 项 → 生产迁移窗口
B3 → B1 → B2 → B4（可与 A 并行，但 B4 依赖 A3 的 as_of 语义）
C1 → C3 → C4 → C2 → C6 → C5
D 批随时可插
```

粗估（单人、含测试）：A 批 3–5 天；B 批 4–6 天；C 批 2–3 天；D 批 1 天。A1/A2 是半天级改动，但会立刻改变门禁行为，必须先有数据侧准备。

## 明确继续冻结

EM-03 盘中估值、自建估值模型/估值表、额外行情服务、两层宇宙统一、新锐榜补门、`risk_as_cap_only` shadow 对照 —— 全部等 A 批关闭后再评估。
