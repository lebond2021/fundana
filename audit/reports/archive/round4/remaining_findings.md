# 遗留问题清单（按严重度）

判定口径：**P0 = 当前正在阻断生产**；**P1 = 不阻断但使「已通过」的结论不成立，或会在下一次真实场景中造成错误发布/数据丢失**；**P2 = 可延后**；**P3 = 记录**。

**当前无 P0（没有正在停摆的故障）。存在 11 项 P1（F-01～F-11），其中 F-01/F-02 是本阶段新发现且最该先修。**

> 校正（2026-12-08 第五阶段 C 批）：原文此处写「10 项 P1」，与下表实际列出的 F-01～F-11 共 11 项不符，已按表格实数改正。

## P1

| ID | 问题 | 证据 | 影响 | 最小修复 |
|---|---|---|---|---|
| **F-01** | 跨源门禁看错日期：`gate.py:491` 用 `screen_run.nav_as_of`（12-07）去 `summarize`，而 `check_daily` 写的是本轮 `business_date`（12-08） | `nav_cross_check` 12-08 有 **17,062 行**，gate 原文「同源同日可比 **24 行**」 | 当日校验实际未进门禁；门禁绿是「只看了 24 行」的结果 | `summarize(conn, business_date=screen_run.business_date)`；缺当日记录时降级 warn 而不是拿旧日顶替 |
| **F-02** | `cross.py:195-196` soft 分支排在 197-205 日期改判之前，date_shift 被吞进 soft | 3,136 条 soft 中 3,130 条 `date_a`=12-04 且 `value_a`=12-07 净值；正确改判后 date_issue=**37.56%** ≫ 5% | `validation_date_alignment` 本应 block 却 pass（1.60%） | 把 soft 分支移到日期改判之后；soft 仅用于「同日、数值在中间带」 |
| **F-03** | `run_context` 以 `business_date` 为主键且 `INSERT OR REPLACE` 不含 `screen_run_id`；`universe_scope` 先 DELETE 再重写；无 status 列 | 隔离库 S1/S2/S3/S6/S7；生产库仅 1 行 | 同日多轮/并发即抹掉发布轮快照，健康检查可读到失败轮 | 见 `run_context_integrity_report.md` §5 的 `context_id` 迁移草案（0046） |
| **F-04** | 有效净值日双口径：池口径 92.64%（发布用）vs 全活跃 88.52%（`health/daily.nav.recomputed`=12-04） | `health/daily` 同一响应内两值并存 | 「12-07 有效」是口径选择的结果；旧规则下 12-07 不该发 | 明确唯一口径（建议全活跃 90%），或把两口径都写进 gate 并在冲突时 warn |
| **F-05** | 236 只新基金 `estab_date` 为 NULL 且从未有净值 → 次日即 `no_nav_never` 永久排除 | `coverage_q.py` 模拟 12-09：no_nav_never 139→375 | 分母被人为缩小，覆盖率虚高；真实缺口不可见 | 补 `estab_date`（目录/公告源）；`estab` 为空时不得判 `no_nav_never`，应单列 `unknown_lifecycle` 并计入分母 |
| **F-06** | 缺口队列只按「整交易日塌陷（<50%）」发现，且要求「前后都有净值」 | 491 对单只单日缺口从未入队；12-04→12-07 周末返回 `[]`；生产队列 0 行 | 「队列空」被误读为「无缺口」 | 增加按基金维度的缺口发现（最新日缺失即入队）；新基金以 `first_seen` 为锚点 |
| **F-07** | `usable_thresholds` 扫 11 键含 3 个恒非 None 元数据 → 退化为 `n>0`；`k=5` 静默吞掉 `threshold_unavailable` 维 | 7 阈值全 NULL、n=100 仍 `usable=True`；5.0% 持有成本基金照常过门 | 部分阈值缺失时永久冻结坏线；12-07 自愈是巧合 | 只检查 7 个 enter 键；缺失维必须阻断（或显式降级为 warn 并在 gate 记录）；补 `MIN_GLOBAL_N` |
| **F-08** | `fund_metric` 无 as_of（PK 三列），完整 PIT 未实现；`fund_metric_daily` 291,528 行/12 as_of **读端为零** | `as_of=2026-11-20` 时 7,996/8,116 行 `end_date > as_of` | 历史筛选/回测不可复现；只能靠 `end_date<=?` 止血 | 方案 A（推荐）：screener 切 `fund_metric_daily` + 补列 + 索引 + `_load_candidates` 按 as_of 取 |
| **F-09** | 备份与生产**同卷**、**无自动备份**、宿主 `fund/backup/20261208T1320/` 为空 | `/app/var/db/fundana-backup-…db` 7.39GB；scheduler/compose 无备份作业 | 卷损坏即库+备份双失；RPO 无保证 | 备份写到卷外（宿主目录或对象存储）+ 每日定时 + 保留 N 份 + 恢复演练脚本 |
| **F-10** | raw 层 5,729 个 sha 永久丢失，其中 **5,272 行 `last_status=ok`** | `rollback_notes.md` §raw；按源 em_zqcc_year 2318 / csrc_lifecycle_pdf 1564 / csrc_lifecycle 730 / em_gmbd 589 | 「已取到」的行回查即 `KeyError`；1.0.0 回退会放大 | 加 raw 存在性巡检（`last_status=ok` 但无 blob → 降级并重取）；补 `_cached_body` 的缺失兜底 |
| **F-11** | `daily.run()` 无互斥锁、无「已有 daily 在跑」检测；`db.py` 仅 15s busy_timeout | `daily.py:74-101`；`db.py:45-49` | 手工 daily 与调度器 daily 并发 → 配合 F-03 写出混搭上下文 | run 表加唯一约束（同 mode 同时只允许一个 running）+ 文件锁；冲突时 controlled_skip |

## P2

| ID | 问题 | 证据 | 最小修复 |
|---|---|---|---|
| F-12 | `guard.py:104` 只在全榜为空时调 `emptycheck`；非正式榜非空即 `ok=True`（S4/S5） | `guard_matrix_probe.out` | 正式榜为 0 时无条件调 `classify`，非正式榜不参与「非空」判定 |
| F-13 | `publish/verify.py:39` 只校验 `validated.json`，不读 DB；演练 A 中 `verify(full=True)` 在指针错位时仍 `ok` | rollback_notes 演练 A | `verify --db` 分支调 `guard.verify_committed` |
| F-14 | R3 无官方回滚；「当前发布」= `max(generation)`，回退必须改 publication 表 | rollback_notes §R3；E1 不可行、E2 推荐、E3 抹审计 | 把「向前重发」写成正式预案；指针回退仅止血且必须 guard 验收 |
| F-15 | `freeze_skipped` 不落库；`config_hash` 不更新；batch_id 不含 config_hash | `engine.py:997-1007/1042-1044/1326-1327`；2026-11-01-v9 有 4 个不同 run hash | screen_run 加 `notes`/`freeze_meta` 列；batch_id 加 config_hash 前缀 |
| F-16 | `health/daily` 不把「run_context 与 recomputed 冲突」升级为告警 | 同一响应内 12-07 vs 12-04 | 冲突时 `nav.status=warn` 并附两口径数值 |
| F-17 | 镜像卫生：无 labels、无 .git、`/app` 残留 `.env`、`audit/`、`r.json`、`r2.json` | 容器内 `ls` | 构建时加 OCI labels（commit/build time）；`.dockerignore` 排除调试残留 |
| F-18 | 审计文档状态矛盾（0043 vs 0045、gen 93 vs 94、21 vs 24 阶段、907 vs 896） | 见 `audit_changelog.md` 第 10 节 | 已就地追加校正节（保留原文） |
| F-19 | 跨源统计细节：`pair_kind` 硬编码 `cross_source`、`source_a` 恒 `em_pzd`、`check_sample` 无 DELETE、missing 不进 `date_buckets`、legacy 无标记字段 | `cross.py:340-382/435/456-458/515`；legacy 382,647 行/338 日 | 按实际 `source_a/source_b` 推导 pair_kind；加 `is_legacy` 列；missing 单独进 gate 检查 |
| F-20 | `require_cross_source=false` 允许长期无独立校验照常发布 | gate.py:550-554 | 至少要求「N 天内有过一次独立跨源样本」，否则 warn |

## P3

| ID | 问题 | 说明 |
|---|---|---|
| F-21 | Docker Desktop 引擎随用户登录启动 | 真正无人登录需 Windows 服务或 WSL2 systemd，属部署形态决策 |
| F-22 | `fund_metric` 同日重跑沿用第一次阈值线 | 可接受（同日口径一致），但需文档化 |
| F-23 | 4 批历史毒化阈值行仍在 live 库 | 已被 `load_frozen` 剔除，可择机清理 |

## 与「是否具备下一阶段条件」的关系

F-01/F-02 未修前，**跨源校验的「通过」不可信**；F-03/F-04 未修前，**发布快照与有效净值日的可审计性不成立**。这三组是进入「多数据源接入」的前置条件。F-05/F-06 决定覆盖率数字是否可信。F-09/F-10 决定灾难恢复是否成立。
