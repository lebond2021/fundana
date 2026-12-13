# 生产验收日志（production_acceptance_log.md）

用途：记录 Stage 5.1 部署（2026-12-08 23:00 起）之后的**真实自然调度**与运行事实。
规则（m06012 §十一）：

- 尚未发生的时间窗口一律标 **PENDING**，不用模拟数据填；
- 合法 `controlled_skip` 允许存在，但「连续长期跳过 / 净值不前进 / 长期无发布」不算稳定；
- 必须区分 `trigger=auto`（调度器触发）与 `trigger=manual`（人工）；
- 每个窗口记录：run_id、notes、耗时、发布代号、覆盖率、缺口、备份、门禁状态。

**当前生产镜像（2026-12-10 14:56 起）**：`fundana:1.0.5` = `sha256:87a1cf0492f4c5555f31d1fe99f20902f4272fc7a7c5cee3ab8ebe6efc51d877`（LABEL `1.0.5` / `f1c7db8`），api 与 scheduler 同 ID、healthy。

历史：Stage 5.1 生产为 `fundana:1.0.2` = `sha256:83446bf28205…`（rc13）→ 12-10 12:48 升 1.0.3（rc38 `sha256:709bc960…`）→ 14:47 升 1.0.4（`sha256:702144ca…`）→ 14:56 升 1.0.5（锁泄漏修复）。

---

## 1. 窗口台账

| # | 窗口（本地时间） | 类型 | 状态 | 依据 |
| --- | --- | --- | --- | --- |
| 1 | 2026-12-08 07:30 | 自然窗口 | **失败（部署前）** | run `20261208T073001-daily-ab8b5c` failed，notes `publish_guard_precheck`（nav_as_of 12-04 ≠ as_of 12-07） |
| 2 | 2026-12-08 13:24:58 | 人工 `--force`（部署前） | 成功 | run `20261208T132458-daily-d710f9`，发布 gen94 `48069f31…`，trigger 字段缺失（旧镜像无 `--source`） |
| 3 | 2026-12-08 21:30 | 自然窗口 | **未执行（维护窗口）** | 20:57:23 停 scheduler 做迁移；21:30 无 run 记录 |
| 4 | 2026-12-08 23:01:38 | 部署后补跑（`trigger=auto`） | **成功** | run `20261208T230138-daily-9c738d` success，notes `types=bond force=False trigger=auto`，发布 gen95 `b511f63f…`，详见 `stage5_deployment_report.md` §6 |
| 5 | 2026-12-09 07:30 | 自然窗口 | **成功（首个自然窗口）** | run `20261209T073001-daily-bf3406` success，`trigger=auto`、`force=False`，554.1s，发布 gen96 `25b882d6…`，详见 §2.2 |
| 6 | 2026-12-09 21:30 | 自然窗口 | **PENDING** | 未发生（09:00 复核时点；下一窗口 `next_run=2026-12-09T21:30:00`） |
| 7 | 连续三个真实交易日（2026-12-09 / 12-10 / 12-11 的收盘后窗口） | 自然窗口 | **PENDING** | 未发生 |

> 第 4 行只能证明「部署后自动触发链路通、无 `--force` 能发布」，**不能**替代自然窗口验收：
> 它是补跑（catch-up），不是 21:30 的定时触发。

## 2. 已记录的生产指标（随窗口推进更新）

### 2.1 2026-12-08（第 4 行，gen95）

| 指标 | 值 |
| --- | --- |
| 应披露基金池 | 8,228 |
| 已取得最新正式净值 | 7,487 |
| 真实覆盖率 | 90.99%（筛选池 7,487 = 100%；monitor 池 9,215 = 84.23%） |
| 新基金 / unknown_lifecycle | 新基金窗口 30 天 629 只（带净值 287，backfill 45.63%）；unknown_lifecycle 99 只 |
| 当前有效净值日 | 2026-12-08 |
| 缺口发现 / 回补 | 队列 2,098（historical_gap 1,486 / missing_on_as_of 473 / never_nav 139），gave_up 0 |
| 指标日期 / 样本量 | metric_as_of 2026-12-08；fund_metric_daily 当日 24,264 行 |
| 正式筛选结果 | universe 8,206 / base_pass 3,077 / formal 105 / locked 7 / published 56 |
| validation_batch | `daily-b495ca2f5143d3dd`（17,061 行 / 8,703 只） |
| 日期异常分类 | same_day 8,273、suspected 29、undetermined 55、missing 345、stale 1；库内日期陈旧 0；数值同时命中两日 4,692 |
| 真实异常率 | date_issue 0.98%（85/8,703），远低于 5% 阈值 |
| 门禁结果 | status warning、blocks `[]`；warnings 7 项（增强榜空、forward 未就绪、估值不可用、发布口径陈旧、榜单漂移、换手、DSR） |
| publication_attempt | attempt 7 = committed（gen95） |
| 备份 | `20261208T230705-daily`，7,661,597,335B，22m4s，verify ok |

### 2.2 2026-12-09 07:30（第 5 行，gen96 —— 首个自然窗口）

窗口由调度器 07:30:00 触发（日志 `触发 07:30 窗口（现在 07:30）`），**没有人工介入、没有 `--force`、没有关任何门禁**。

| 字段 | 实测值 |
| --- | --- |
| trigger / run_id / status | `auto` / `20261209T073001-daily-bf3406` / `success`（07:30:01 → 07:38:29，554.1s） |
| notes | `types=bond force=False trigger=auto` |
| 是否 force | 否 |
| 目标日期 / 有效净值日 | business_date 2026-12-09（任务日）；nav_as_of = metric_as_of = **2026-12-08** |
| 应披露池 / 覆盖 | 8,228 / 7,502 → **91.18%**（较 gen95 的 90.99% +0.19pp，覆盖 +15 只） |
| 三池成员 | screening 7,502（当日 100%）/ monitor 9,215（84.4%）/ unknown_lifecycle 99 / pending 1 / stale 28 |
| 新基金补全 | 30 天窗口 629 只，带净值 287（45.63%，与上一窗口持平） |
| validation_batch | `daily-b03e4513f241c4ae`（17,061 行，run 归属本轮）；抽样 `cross_sample-7f73a4c37acdc970`（1,419 行） |
| 日期异常 | same_day 8,275 / suspected 28 / undetermined 54 / missing 345 / stale 1；**date_issue 83 = 0.95%**；soft 0、mismatch 0 |
| 筛选结果 | universe 8,206 / base_pass 3,077 / formal 105 / published 56 / locked 7 / watch 63 / rookie 30 / core 38 / core10 10；8 个榜：stable 56、enhanced 0、core 38、core10 10、long 0、watch 63、locked 7、rookie 30 |
| 发布结果 | generation **96** = `25b882d696c04f74851e5d525a0e75fa`，run `20261209T073753-screen-a6bbca`，context_id `b1799ce03464e95a2640773c833799d2`，status committed |
| 一致性 | 指针 = `runs/20261209T073753-screen-a6bbca/revisions/25b882d6…`；`publication_state.json` generation 96 同路径；`verify --db` → **ok=true**（files+db 双侧）；备份 manifest 的 reports.consistent_with_db=true |
| 门禁 | status **warning**、blocks `[]`；warnings 6 项：enhanced_empty、forward_not_ready、valuation_unavailable、**stale_publication**、board_drift、dsr_skill（比上一轮少 `turnover`） |
| 缺口队列 | 未解决 **2,096**（historical_gap 1,486 / missing_on_as_of 471 / never_nav 139）；本轮新增 13 条、成功回补 15 条、gave_up 0；missing 已尝试 473 条、never 已尝试 27 条 |
| 应披露未取得当日净值 | **726 只**（8,228 − 7,502） |
| raw 证据 | 巡检报 476 条缺失（已重取 24 / 失败 16）；库内 `origin=original` 91,948 + `refetch` 25 |
| 自动备份 | `20261209T073914-daily`：07:39:14 → 07:57:11（**1,077s**），7,768,282,718B，DB generation 96、quick_check ok、reports↔DB 一致 |
| 心跳 | `last_run_at 07:39:14 / last_exit 0 / last_duration_s 554.1 / last_backup_at 07:57:11 / last_backup_exit 0 / next_run 21:30`；`/health/daily` 的 scheduler 块 ok（21s 前） |
| daily 锁 | fence **2**，owner `4ab0befcddae:2767:861c6d0e`，心跳推进到 07:38:03，**07:39:14 正常释放** |
| 异常 | 全程无 `database is locked`（scheduler 日志 0 次）；无重复触发（每个窗口仅 1 次 `daily start`） |

**两点必须写清的事实**：

1. **有效净值日没有前进**（12-08 → 12-08）。这是正常的：12-09 的正式净值在收盘后才披露，07:30 窗口只能拿到 12-08；前进要等 21:30 窗口。
2. **同一有效净值日被发布了两次**（gen95 23:06 / gen96 07:38）。门禁把它识别为 `stale_publication` **warning**（不阻断）。原因与影响见 §7 观察项 F-30。

### 2.3 覆盖率与质量趋势（逐窗口追加）

| 日期 | 应披露池 | 覆盖 | 覆盖率 | screening | monitor | 缺口队列 | 发布代号 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-08 | 8,228 | 7,487 | 90.99% | 7,487（100%） | 9,215（84.23%） | 2,098 | gen95 `b511f63f…` |
| 2026-12-09 | 8,228 | 7,502 | 91.18% | 7,502（100%） | 9,215（84.4%） | 2,096 | gen96 `25b882d6…` |
| 2026-12-10 | — | — | — | — | — | — | PENDING |
| 2026-12-11 | — | — | — | — | — | — | PENDING |

## 3. 自动备份台账

| 时间 | 目录 | 大小 | 耗时 | DB generation | reports 一致性 | verify |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-08 20:57–21:20 | `prod-pre102/20261208T205752-pre-1.0.2`（迁移前，含 raw，PROTECTED） | 7,621,335,629B | 23m7.5s | 94 | true | ok |
| 2026-12-08 23:07–23:29 | `20261208T230705-daily` | 7,661,597,335B | 22m4s | 95 | true | ok |
| 2026-12-09 07:39–07:57 | `20261209T073914-daily` | 7,768,282,718B | 17m57s（1,077s） | 96 | true | ok（manifest 的 app.image/image_id 仍为空 → 待二.3） |

保留策略：keep_daily 7 / keep_weekly 4；`pre-` 前缀 + `PROTECTED` 不参与 prune。
备份独立性（§七.5）：周期备份与 daily 成败解耦（`backup_due`），daily 连续失败仍会备份；
首次启动有 1 小时宽限，避免 `depends_on: service_healthy` 启动死锁。

## 4. 新增告警（m06012 §十一 建议项，rc13 起生效）

| 告警 | 判据 | 阈值配置 | 状态 |
| --- | --- | --- | --- |
| 连续无新有效净值日 | `nav.lag_days >= ops.nav_stale_fail_days` → **fail** | 默认 5 天（代码常量 `DEFAULT_NAV_STALE_FAIL_DAYS`，未写进 config，避免改动 config_hash） | 已实现，测试覆盖 |
| 长期无新成功发布 | 最近 publication 的 `created_at` 距今 `>= ops.publish_stale_fail_days` → **fail** | 默认 5 天（`DEFAULT_PUBLISH_STALE_FAIL_DAYS`） | 已实现，测试覆盖 |
| 调度器心跳 | 心跳年龄 > `ops.heartbeat_max_age_s`（900s） → fail | 已有；rc12 起长任务期间由 `run_with_beat` 保活 | 已修复并在生产验证（health/daily 503 → 200） |

两条新告警的意义：12-04→12-08 那段「发布停摆 4 天」在当时不会让任何一处变红，
现在同样的状态会在第 5 天直接 fail。

## 5. 每个窗口的取证命令（照抄即可）

```bash
# 窗口是否由调度器触发、有没有 --force
docker exec fundana-api python -c "import sqlite3;c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True);print(c.execute(\"SELECT run_id,status,notes,started_at,finished_at FROM run WHERE mode='daily' ORDER BY started_at DESC LIMIT 3\").fetchall())"

# 最新发布与其上下文
docker exec fundana-api python -c "import sqlite3;c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True);print(c.execute('SELECT generation,publication_id,run_id,nav_as_of,context_id,status FROM publication ORDER BY generation DESC LIMIT 2').fetchall())"

# 覆盖率与缺口
curl -s http://127.0.0.1:8091/api/v1/health/daily | python -c "import json,sys;d=json.load(sys.stdin)['data'];print(d['status'],d['checks']['nav']['detail']);print(d['checks']['gap']['detail'])"

# 备份台账
ls -1 /c/Users/nick/Documents/fund/fund/backups | tail -5

# 心跳（长任务期间应当是几十秒，不是几小时）
docker exec fundana-api python -c "import json;print(json.load(open('/app/var/state/scheduler-heartbeat.json'))['updated_at_local'])"
```

## 6. 变更记录

| 时间 | 变更 | 原因 |
| --- | --- | --- |
| 2026-12-08 23:00 | 生产迁移 0046–0050；`fundana:1.0.2`（rc11）上线 | m06012 条件授权 |
| 2026-12-08 23:39 | 切 rc12（仅 `deploy/docker/scheduler.py` 改变） | D-1：长任务期间心跳停摆导致 `/health/daily` 503 |
| 2026-12-08 23:49 | 切 rc13（`ops_health.py` 两条告警，`sha256:83446bf2…`） | §十一 建议项：连续无新净值日 / 长期无发布；切换后 8 接口 200、health/daily 200 warn |
| 2026-12-08 23:55 | 清理演练容器与卷（`fundana-g6-api`/rc10、`fundana-rb-api`/1.0.1、13 个 drill/restore 卷） | §八 第 11 步「确认无旧版写入任务」；卷占用 145.6GB→41.9GB；保留 1.0.1 与 rc11 镜像作回滚/验收证据 |

## 7. A 轨专项证据：长任务心跳、锁、重复执行（rc13）

> **口径校正（2026-12-09 Stage 6.1，m07700 §二）**：12-08 23:01:38 的补跑跑在 **rc11** 镜像上，
> 而心跳停摆修复（`run_with_beat`）是 23:39 的 rc12 才进镜像。因此该轮**不能**作为 rc13 心跳行为的证据，
> 下表"12-08 23:01 补跑"列只作历史对照；rc13 的有效证据只有 12-09 07:30 及之后的自然窗口。

| 检查项 | 12-08 23:01 补跑（rc11，仅历史对照） | 12-09 07:30 自然窗口（rc13，有效证据） | 判定 |
| --- | --- | --- | --- |
| daily 运行期间心跳推进 | 有（run_with_beat，30s 周期） | 有，07:38:03 最后一次 | 通过 |
| health/daily 是否出现不合理 503 | 无（轮询期间恒 200） | 无（07:30–07:39 采样恒 200） | 通过 |
| 任务在跑被判失效 | 未发生 | 未发生（scheduler 块恒 ok） | 通过 |
| `database is locked` | 0 | 0（scheduler 日志全文计数 0） | 通过 |
| daily 锁释放 | 正常 | fence 2，07:39:14 释放，status 无 holder | 通过 |
| 重启后重复执行已完成窗口 | 不适用 | 未发生（每窗口仅 1 次 `daily start`） | 通过 |
| 备份期间心跳 | 备份为子进程，主循环继续 beat | 07:39:14→07:57:11 期间 beat 正常，last_backup_exit 0 | 通过 |

> 说明：备份阶段心跳仍由 scheduler 主循环推进（`run_backup` 是 `subprocess` 调用，不阻塞 beat），所以备份 18 分钟内 health/daily 没有掉到 503。

## 8. 观察项 F-30：同一有效净值日被发布两次（P2；Stage 6.2 已修，代码+隔离验证，生产未生效）

**现象**：gen95（2026-12-08 23:01 补跑，**rc11**）与 gen96（2026-12-09 07:30 自然窗口，rc13）的 `nav_as_of` 都是 2026-12-08，两次都 committed。门禁给出的 `stale_publication` 是 **warning**，不阻断。

**根因（已定位到判据，不是猜）**：`daily.py` 的 controlled_skip 决策在**采集之前**执行，用的是上一轮快照阶段的覆盖率（12-09 07:30 时点 7,771/8,754 = 88.77%，低于 90%），因此判定「需要跑」；采集完成后按 bond 口径统计是 7,502/8,228 = 91.18%，并且有效净值日仍是 12-08 —— 即**决策用的分母/口径与发布用的口径不是同一套**。

**影响（实测，非估计）**：多一次发布、覆盖率 +0.19pp、审计里多一条 generation；**榜单成员完全不变**。gen95（run `20261208T230542-screen-8d1097`）与 gen96（run `20261209T073753-screen-a6bbca`）的逐榜对照（只读查询 `screen_pick`）：

| 榜 | gen95 | gen96 | 进入 | 离开 | 换手 |
| --- | --- | --- | --- | --- | --- |
| bond_stable | 56 | 56 | 0 | 0 | 0.00 |
| bond_core | 38 | 38 | 0 | 0 | 0.00 |
| bond_core10 | 10 | 10 | 0 | 0 | 0.00 |
| bond_watch | 63 | 63 | 0 | 0 | 0.00 |
| bond_locked | 7 | 7 | 0 | 0 | 0.00 |
| bond_rookie | 30 | 30 | 0 | 0 | 0.00 |

同日多轮发布不会错误增加持有天数、连续入榜次数、换手率与历史策略表现：①`bond_locked` 的持有期来自 `fees/model.py` 的 `holding_days` 入参（用户输入），不按发布次数累计；②代码里不存在"连续入榜次数"指标（`grep -rn "streak|入榜次数" fundana/` 无命中）；③换手率是两次发布间的成员差分（`audit/turnover.py`），本轮实测 0.00，多一次发布只多一条 0 换手记录。

**处置（Stage 6.2 已落盘 rc19，生产未生效）**：采用「采集后二次判定」并加强——

1. 采集/回补/计算全部完成后，用 `publish.signature` 的输入指纹判定是否发布：`nav{date,rows,sha256}`、`universe{hash,size,covered}`、`metric{rows,max_end}`（不含 `computed_at`）、`thresholds{batch_id,rows,created_at}`；无变化 → `stage=publish_skip / status=controlled_skip / reason=no_material_change`。合法修订（上游改净值、阈值批次变化）仍会发布，不会被「净值日期相同」一刀切。
2. 第二层修掉一个真实缺陷：`input_digests()` 原先把 `universe.context_id` 计入指纹，而 `context_id=sha1("ctx|run_id|bd")` 每轮都变 → 同日重跑永远判 `material_change`。隔离卷 daily2 因此仍发布 gen98；修复后 daily4 判 `publish_skip`，`max(generation)` 停在 99。
3. 生产仍跑 rc13 的旧判定（且 F-32 的 `signature_error` 在生产持续发生），因此**下一次同日重跑仍会重复发布**，直到部署 rc22。
4. 第一层「决策分母与发布分母不同源」的根因未被这条修复消除，只是被更强的第二层兜住；若要彻底统一分母，属后续小版本决策项（m08764 §五 已批准统一基金池与覆盖率定义，实现未做）。

## 9. 待确认事项（不阻塞 A 轨）

1. §二.1–二.10 十项建议：等用户确认后纳入下一小版本，不在冻结期实施。
2. F-30 的修法（改判据 or 采集后二次判定）需用户选一个方向。
3. 12-09 21:30 / 12-10 / 12-11 三个窗口仍 PENDING，需等真实时间到达后按同样字段补记。

## 10. A 轨巡检（2026-12-09 09:00，只读）

07:30 窗口结束后的稳态复核，全部只读（`file:...?mode=ro`），未触发任何写入。

| 检查项 | 实测 | 判定 |
| --- | --- | --- |
| 容器 | `fundana-api` / `fundana-scheduler` Up 9h（healthy），镜像 `fundana:1.0.2`，RestartCount 0 | 通过 |
| 今日 daily 轮次 | `SELECT COUNT(*) FROM run WHERE mode='daily' AND started_at>='2026-12-09'` = **1** | 通过（无重复执行） |
| 最近三轮 daily | 12-09 07:30 success(auto) / 12-08 23:01 success(auto) / 12-08 13:24 success(manual, force=True) | 与台账一致 |
| 最新发布 | gen96 `25b882d6…`，run `20261209T073753-screen-a6bbca`，context `b1799ce0…`，nav=metric=12-08，committed | 通过 |
| publication_attempt | attempt 8 = committed(gen96)，无 failed 残留 | 通过 |
| 运行上下文 | `b1799ce0…`：universe 8,228 / covered 7,502 / 91.18%，screening 7,502 / monitor 9,215 / unknown 99 / pending 1 / stale 28 / 新基金回补 45.63% | 与 §2.2 一致 |
| validation_batch | `daily-b03e4513f241c4ae`（17,061 行）+ `cross_sample-7f73a4c37acdc970`（1,419 行），均 completed，run 归属本轮 | 通过 |
| daily 锁 | `released_at 07:39:14`、`fence 2`、run_id 为本轮 | 正常释放 |
| 心跳 | `updated_at_local 08:59:11`（<1 分钟）、`next_run 2026-12-09T21:30:00`、`last_exit 0`、`last_backup_exit 0` | 通过 |
| health/daily | HTTP 200，status=warn（run ok / nav ok 91.18% / gap warn / cross ok / raw warn） | 符合预期 |
| 缺口队列 | historical_gap 1,486（tried 0）/ missing_on_as_of 486（tried 473）/ never_nav 139（tried 27），gave_up 0 | 未变（B 轨已定位伪缺口与饥饿） |
| 备份 | `20261209T073914-daily` 存在，7,768,282,718B，verify ok | 通过 |

**结论**：A 轨稳态无新增阻断问题；第 6 行（21:30）与第 7 行（连续三个交易日）仍 PENDING，等真实时间到达后按 §2.2 同一字段补记。

## 11. A 轨只读巡检（2026-12-09 11:24）

| 项目 | 实际值 | 判定 |
|---|---|---|
| 最新 screen_run | `20261209T073753-screen-a6bbca` success | 与 07:30 窗口一致，无新增轮次 |
| publication | gen **96** `25b882d696c04f74851e5d525a0e75fa` / nav=metric 2026-12-08 / status committed / context `b1799ce03464e95a2640773c833799d2` | 一致 |
| run_context_v2 | business_date 2026-12-08、universe 8,228、covered 7,502、91.18% | 与发布一致 |
| scheduler 心跳 | updated 11:24:11、last_run 07:39:14（exit 0）、last_backup 07:57:11（exit 0）、next **21:30**、last_duration 554.1s | 健康 |
| publication_attempt | 8 行 | 无新增 |
| schema | `0050_publication_recovery.sql` | 未迁移 |
| 21:30 自然窗口 | 未发生（11:24 时点） | **PENDING，不得记通过** |

**F-31 在生产仍在发生（P2，非阻断）**：12-09 07:30 轮 `index` 阶段 `ok=false`，`chinabond` 子阶段 `status=exception`、`rows=0`、`error="name 'raw_origin' is not defined"`；三个基准指数改走 `tx_index_kline`（各 2,000 行、`from_cache=true`、最后 2026-12-08），所以指数本身没有断，只是中债指数序列当天没有更新。修复已在工作树（rc17 镜像实测 `chinabond ok=true` 6,235 行），随下一次小版本部署；部署后首轮会把 12-08 起的中债序列补齐（该接口一次返回全历史，无需单独回补脚本）。

## 12. A 轨只读巡检（2026-12-09 14:00）

| 项目 | 实际值 | 判定 |
|---|---|---|
| 最新 publication | gen **96** `25b882d696c04f74851e5d525a0e75fa` / run `20261209T073753-screen-a6bbca` / nav=metric 2026-12-08 / status committed / created 07:38:29 | 与 07:30 窗口一致，无新增代次 |
| publication_attempt | 最新 3 行 = gen96/95/94，均 committed，无 failed | 通过 |
| run_context_v2 | 两行同为 business_date 12-08：`b1799ce0…`（universe 8,228 / covered 7,502 / **91.18%**，属 gen96）与 `0e7bf9fc…`（7,487 / 90.99%，属 gen95） | 与 §2.2/§2.3 一致；append-only 生效，旧上下文未被覆盖 |
| schema | `0050_publication_recovery.sql`（75 张表） | 未迁移（B 轨的 0051 只在隔离卷） |
| 镜像 | `fundana-api` / `fundana-scheduler` = `sha256:83446bf2…`（rc13），healthy，RestartCount 0 | 冻结中，未切换 |
| 缺口队列 | historical_gap 1,486 / missing_on_as_of 471 / never_nav 139 = **2,096**，gave_up 0 | 与 07:30 一致（B 轨已定位 1,349 条 weekly 伪缺口与队列饥饿） |
| daily 锁 | `released_at 2026-12-09T07:39:14`、`fence 2`、run_id `20261209T073001-daily-bf3406` | 正常释放，无残留持锁 |
| scheduler 心跳 | `updated_at_local 13:58:12`、`next_run 2026-12-09T21:30:00`、`last_run 07:39:14 exit 0`、`last_duration 554.1s`、`last_backup 07:57:11 exit 0`、`backup_dir /backup` | 健康 |
| 今日 daily 轮次 | 只有 `20261209T073001-daily-bf3406`（mode=daily）一轮，trigger=auto | 无重复补跑 |
| 21:30 自然窗口 | 未发生（14:00 时点） | **PENDING，不得记通过** |
| 12-10 / 12-11 窗口 | 未发生 | **PENDING** |

**结论**：A 轨在 13:23–14:00 期间无新增写入、无新发布、无新告警；生产仍是 rc13 / schema 0050 / gen96 / nav 12-08 / 覆盖 91.18%。第 6、7 行仍为 PENDING。

**与 B 轨的边界**：本轮 B 轨所有验证（0050→0051 迁移、四轮 daily、备份演练、缺口公平消费）都跑在隔离卷 `fundana-p62` / `fundana-p62-reports` 上，**生产库与生产卷零写入**（B 轨只通过 `file:…?mode=ro` 只读挂载与 `docker exec` 只读查询取数）。

## 13. A 轨只读巡检（2026-12-09 17:10，Stage 6.3）

| 项目 | 实际值 | 判定 |
|---|---|---|
| 镜像 | api / scheduler = `fundana:1.0.2` `sha256:83446bf2…`（rc13），Up 17h，healthy，RestartCount 0 | 冻结中，未切换 |
| schema | `0050_publication_recovery.sql`（50 条迁移记录，0046–0050 于 2026-12-08T23:00:48 同批应用，75 表） | 未迁移（0051/0052 只在隔离卷） |
| publication | gen **96** `25b882d696c04f74851e5d525a0e75fa` / run `20261209T073753-screen-a6bbca` / nav=metric **2026-12-08** / committed | 与 07:30 一致，无新增代次 |
| run_context_v2 | 最新 business_date 2026-12-08：universe 8,228 / covered 7,502 / **91.18%** | 一致 |
| 缺口队列 | 2,096（historical 1,486 / missing 471 / never 139） | 未变（0051 重分类只在隔离卷） |
| 12-09 07:30 窗口 | run `20261209T073001-daily-bf3406` success / trigger=auto / 554.1s | 通过（1/6） |
| 12-09 21:30 | 未发生（17:10 时点，next_run 21:30） | **PENDING** |
| 12-10 / 12-11 窗口 | 未发生 | **PENDING** |
| F-31 | 生产 `index` 阶段仍 `ok=false`、`chinabond` `name 'raw_origin' is not defined` | 未部署修复 |
| 生产写入 | 本轮全部验证在隔离卷（fundana-rc23 / rc23b / rc23-reports2 / rc23b-reports），生产库零写入 | 边界守住 |

**结论**：截至 17:10，A 轨自然窗口 **1/6 通过**，交易日口径 **0/3**；生产仍是 rc13 / 0050 / gen96 / nav 12-08 / 91.18%。按 m09661 §八，G1 未满足，本轮不执行 1.0.2.1 升级。

## 14. A 轨只读巡检（2026-12-09 17:27，Stage 6.3 收口）

| 项目 | 实际值 | 判定 |
|---|---|---|
| 镜像 | api / scheduler = `fundana:1.0.2` `sha256:83446bf2…`（rc13），Up 18h，healthy | 冻结中 |
| schema | `0050_publication_recovery.sql` | 未迁移 |
| publication | gen **96** `25b882d696c04f74851e5d525a0e75fa` / nav **2026-12-08** / committed | 无新增代次 |
| 今日 daily 轮次 | 1 轮（`20261209T073001-daily-bf3406`，trigger=auto，success） | 无重复补跑 |
| 12-09 21:30 | 未发生（17:27 时点，next_run 21:30） | **PENDING** |
| 12-10 / 12-11 | 未发生 | **PENDING** |

**结论**：17:27 复核与 17:10 一致，A 轨 **1/6 窗口、0/3 交易日**；生产零写入。B 轨本轮全部证据（含 rc27 回放 gen95/gen96 与 publish_skip）均在隔离卷 `fundana-rc23b` 产生，**与生产无关**——不要把隔离副本的 generation 96 与生产 gen96 混为一谈（生产 gen96 = `25b882d6…`，隔离 gen96 = `43868212…`）。

**Stage 6.3 对 A 轨的净影响：0**。F-30 第一层、F-37、F-39、`--business-date` 全部只存在于工作树与 rc27 镜像，生产仍按旧算法运行；F-31 仍在生产 `index` 阶段报 `name 'raw_origin' is not defined`（指数靠腾讯备用源兜住）。

---

## 15. 2026-12-09 21:30 自然窗口：**失败**（F-37 生产暴露，rc13）

| 项 | 值 |
| --- | --- |
| run | `20261209T213002-daily-c27253` |
| status / notes | **failed** / `publish_exception` |
| 时间 | 21:30:02 → 21:39:54（592s），trigger=auto，force=False |
| snapshot | 写入 **7,710** 行 `nav_date=2026-12-09`（rc13 无 F-39 守卫，按 showday[0] 全写） |
| run_context | context `7758a0fad469ae2cc735d9c8528724a0`，business 12-09，**nav_as_of = metric_as_of = 2026-12-04**，universe 8,742 / covered 8,259 = **94.47%**，screening 7,710，unknown_lifecycle 322，new_fund_backfill 44.99% |
| validation_batch | `daily-e17592600f653e14`：17,077 行，same_day 8,257 / suspected 59 / missing 329 / undetermined 58，ambiguous_equal_dates 4,443 |
| cross_sample | `cross_sample-1471d9899a6b6afd`：1,422 行 / 12 只 / dj_nav / pass 1,422 / mismatch 0 |
| gate precheck | ok=true，warnings `formal_board_empty[bond_enhanced]`（合法空榜） |
| screen_run | `20261209T213912-screen-4f437f`：base 3,066 / formal 101 / published 56；榜 stable 56 / core 35 / core10 10 / locked 9 / watch 62 / rookie 30 |
| publish | **`publication_older_than_current`**：新 run nav_as_of=12-04 < 当前 gen96 的 12-08 → 拒绝 |
| 发布结果 | **无新发布**，gen96 `25b882d696c04f74851e5d525a0e75fa` 仍是当前发布 |
| 锁/心跳 | fence 3，heartbeat 21:39:24，released 21:39:54；无 `database is locked`；本窗口仅 1 次 daily start |

### 根因

rc13 **没有** F-37 的 eligible 分母修正：12-09 当日覆盖 7,710 / 8,742 = 88.19% < 90% → 有效净值日回退到最近一个 ≥90% 的日期 = **12-04**（94.47%）→ 发布守卫按设计拒绝更旧的发布。

这是**已知缺陷 F-37 的生产首次暴露**，不是新缺陷；候选 rc25+ 已修（隔离实测有效日可正确选 12-09），但从未部署。

### 数据质量核查（只读，21:42–21:43）

- `nav_1209` = 7,710 行；其中 6,649 行与 12-08 不同、1,052 行与 12-08 相同。
- 用快照自身的 `prev_unit_nav` 字段分类（决定性证据）：`new_cur_prev_1208` **6,678**（已披露 12-09，prev=12-08）/ `flat_cur_eq_prev_eq_1208` **1,059**（12-09 与 12-08 同值且 prev=12-08 → 上游确认平盘）/ `no_cur` 38 / `cur_1208_prev_other` 2。
- 即 **12-09 行不是幻影行**：上游对每只都把 prev 更新为 12-08，1,059 只是真实平盘（与历史相邻日同值率 11.9% 同量级）。
- TX-03 在 21:42 对 A/B 两组各 20 只全部 `tx_no_1209` → 腾讯当日尚未更新，**不能用来裁判同日数据**（这也再次说明 TX-01 当日增量为 0）。

### 副作用（未发布，但已写库）

- `fund_metric_daily` 的 **12-04** 行被重写 25,179 条（computed_at 21:30:20–21:38:00）；12-08 行未动（max computed_at 07:36:46）。
- `screen_run` / `screen_pick` 新增一套基于 12-04 数据的筛选结果（未被发布，仅内部产物）。
- 生产 `publication` 未变；指针 / state / revision 未变。

### 对 A 轨验收的影响

- 窗口计数：尝试 2 / 通过 1 / 失败 1 → **1/6 通过**。
- 12-09 作为交易日：早间通过、晚间失败 → **该交易日不算通过**，仍 **0/3**。
- 失败原因是**门禁与守卫正确工作**（拒绝更旧发布），不是数据被污染；但窗口失败本身是可用性问题。

### 最小修复方案（待用户批准，未执行）

| 选项 | 做法 | 代价 / 风险 |
| --- | --- | --- |
| A | 部署 rc30（含 F-37 修正）→ 有效日可正确选 12-09 | 需维护窗口 + 0052 迁移批准；与 G1 互为前提，需用户裁决顺序 |
| B | 数据侧补齐 12-09 缺口至 ≥90%（需 +158 只；8,742×90% = 7,868） | 需生产写；缺口队列下一轮可能自然补上，不保证 |
| C | 观察 12-10 07:30：showday 回到 [12-09,12-08]，隔夜披露可能把 12-09 覆盖推过 90% | 零写入；但分母每日增长，可能反复回退 |

**本轮不执行任何生产写。** 三项均需用户明确批准。

## 16. 2026-12-10 07:30 自然窗口：skipped（rc13，窗口实际 08:00 补跑）

| 项目 | 实测 | 证据 |
| --- | --- | --- |
| 调度时间 | 07:30 未执行；08:00:31 scheduler 重启后补跑 07:30 窗口 | `docker logs fundana-scheduler`：`scheduler up` → `触发 07:30 窗口（现在 08:00）` → `daily start ... --source auto` |
| 补跑原因 | 宿主/Docker 在 07:30 未运行（Docker Desktop 随登录启动，F-21）；catch-up 12h 内正确触发 | 心跳 `started_at`=08:00:31，`last_slot` 仍为上一窗口 12-09T21:30 |
| run | `20261210T080034-daily-68287f`，08:00:34→08:05:02（268s） | run 表 status=`skipped`、notes `trigger=auto` |
| 结果 | **skipped**，reason=`no_new_effective_date` | notes 全文：nav_date 12-09、as_of **12-04**、prev_max 12-09、prev_effective 12-04、metric_current_pct 99.36 |
| 有效净值日 | 仍 **2026-12-04**（未前进） | 同 notes；新 run_context `8a9db5ddc6b2d9606d0b049934c16bee` nav_as_of=12-04 |
| 覆盖率 | 12-09 净值 **7,815** 行 / universe 8,742 = **89.40%**（<90%）；回退到 12-04 后 8,312/8,742=**95.08%** | `fund_nav_daily` 12-09=7,815、12-08=7,834；run_context_v2 covered 8,312 |
| 池构成 | included 8,382 / lifecycle 445 / no_nav_never 40 / stale_no_nav 28 / unknown_lifecycle **319** / grace 1 | notes.by_reason |
| 副作用 | 仅新增 1 行 run_context_v2；**未重算指标、未建 screen_run、未产生 publication_attempt** | skip 发生在 metrics 之前（`daily.py` skip_decision 分支） |
| 发布 | 未发布；publication 保持 gen96 `25b882d696c04f74851e5d525a0e75fa` nav 12-08 | publication 表最新 gen=96 |

**性质判断**

* 与 12-09 21:30 同根因：rc13 缺 F-37 的日期下界保护，有效日仍会回退到 12-04；覆盖率按全量分母 89.40% 不达标，回退后又被 `as_of <= prev_effective` 判为"无新有效日"而跳过。
* 与 21:30 的区别：21:30 是 **failed**（一路跑到 publish，被 `publication_older_than_current` 拒绝），本轮是 **skipped**（在指标计算前被 skip_decision 拦下）。后者不再污染历史指标，但同样不产生新发布。
* **生产自本窗口起进入"无新有效净值日"停滞态**：只要 12-09 全量分母覆盖率 <90%，每个窗口都会重复 skipped。这正是 Stage 6.5 §十一 建议新增的"连续无新有效净值日"告警所描述的状态。

**对 A 轨验收的影响**：窗口计数 = 已发生 3（12-09 07:30 通过 / 12-09 21:30 失败 / 12-10 07:30 skipped）；连续合格交易日 = **0**；12-10 不能记为通过。


## 17. 2026-12-10 08:52 只读复核（生产未变、停滞态持续）

| 项目 | 实测 | 备注 |
| --- | --- | --- |
| schema | `0050_publication_recovery.sql`（applied 2026-12-08T23:00:48） | 0051–0055 仍未迁移 |
| publication | 最新 gen96 `25b882d696c04f74851e5d525a0e75fa`（nav/ metric 12-08，2026-12-09T07:38:29）；gen95 `b511f63f…`、gen94 `48069f31…` | 无新增行 |
| 今日 run | 仅 `20261210T080034-daily-68287f` status=skipped | 其后无 run、无 screen_run、无 attempt |
| nav 行数 | 12-09 **7,815** / 12-08 7,834 / 12-07 7,818 / 12-04 **8,312** | 12-04 从 8,259 增至 8,312 属历史回补行（prev 回补与缺口补齐），不是 12-09 的价值 |
| 指标表 | `fund_metric` end_date=12-04 **74,331** 行、11-03 67,167、11-19 67,095 | 事故改写后的 12-04 basis 仍在，**12-08 当前行仍缺失** |
| daily_lock | fence 4、owner `…:8:16dc093b`、run 20261210T080034、acquired 08:00:32、released 08:05:02 | 已正常释放 |
| 自然窗口 | 12-10 21:30 未到（PENDING） | 已发生 3 窗口：1 通过 / 1 failed / 1 skipped |

**结论**：生产仍处"无新有效净值日"停滞态；本轮所有修复均在候选镜像与隔离卷中，生产变更 = 0。停滞只能靠批准 rc34 部署（F-37/F-42）解除，或 12-09 覆盖率自然达到 90%（需再 +158 只，当前 7,815/8,742）。

## 18. 生产只读复核（2026-12-10 09:48，rc34 候选定版时点）

| 项 | 实测 | 相对上一条（08:52） |
| --- | --- | --- |
| 容器镜像 | fundana-api / fundana-scheduler 仍 `fundana:1.0.2`（rc13 `sha256:83446bf2...`），healthy，RestartCount 0 | 未变 |
| schema | `0050_publication_recovery.sql` | 未变；0051-0055 只在隔离副本应用 |
| publication | gen96 `25b882d696c04f74851e5d525a0e75fa` / run `20261209T073753-screen-a6bbca` / nav=metric 2026-12-08 | 未变 |
| 净值 | 12-09 7,815 行（89.40% 全量分母 / 93.26% eligible） | 未新增；21:30 前无新披露则仍是同一形态 |
| 指标 | `fund_metric` end_date=12-04 74,331 行，12-08 当前行仍 9 行 | 未变（事故副作用仍在） |
| 自然窗口 | 已发生 3 个：12-09 07:30 ok / 12-09 21:30 failed / 12-10 07:30 skipped；12-10 21:30 PENDING | 未变 |
| 本轮隔离侧新增 | rc34 最终候选（`sha256:f1cb8da6...`）；F-45 修复 + 2 项测试；rc34 复证 restore 8,293 文件 + 8 接口 200；DJ-03/TX-01 融合闭环；影子双目标日 compare | 全部不触生产 |

**结论**：生产变更仍为 0（开发侧零写入）；停滞态未解除。解除条件与上一节相同，候选版本由 rc32 更新为 **rc34**；是否部署仍待用户批准（D-1）。

---

## 18A. 2026-12-10 部署 1.0.3 与验收重新起算（Stage 6.6；原编号与 §17 冲突，此处改名保留原文）

### 17.1 部署记录（实际时刻，+08:00）

| 步骤 | 时刻 | 结果 |
| --- | --- | --- |
| 停写 | 11:56 | `docker compose stop scheduler api`，确认无活跃 run、锁 fence 4 已释放 |
| 状态包 | 11:56:24 起，1,380.2s | `backups/prod-pre103/20261210T115624-pre-1.0.3`，8,162,956,038B，含 raw |
| 状态包校验 | 约 12:32 | `verify` ok=true、problems=[]；`touch PROTECTED` |
| 迁移 | 约 12:33 | applied 0051–0055，schema 0055，78 表，generation 仍 96 |
| 切镜像 | 约 12:37 / 12:41 | tag `fundana:1.0.3`（rc37 → rc38），`.env` 持久化 FUNDANA_IMAGE |
| API 验证 | 约 12:40 | 7 接口 200，`verify --db` ok=true；`health/daily` 503（scheduler 停） |
| 指标修复 | 约 12:41–12:43 | rc38 `repair-metrics --as-of 2026-12-08`：archived 75,546 / recomputed 8,394 / failed 0 |
| scheduler 启动 | 约 12:43 | 心跳 next_run 2026-12-10T21:30，last_exit 0 |
| 部署后 daily（无 force） | 12:44:19–12:48:08 | `skipped / coverage_below_publish_threshold`，gen 96 保留 |

维护窗口实际占用约 **52 分钟**（含 23 分钟备份 + 13 分钟哈希校验）。

### 17.2 自然窗口台账（更新）

| # | 窗口 | 版本 | trigger | 结果 | 说明 |
| --- | --- | --- | --- | --- | --- |
| 1 | 12-09 07:30 | rc13 | auto | **成功** | gen96，nav 12-08，91.18% |
| 2 | 12-09 21:30 | rc13 | auto | **FAILED** | 回退 12-04，publication_older_than_current 拒绝（F-37） |
| 3 | 12-10 07:30 | rc13 | auto（catch-up 08:00） | **skipped** | 宿主未运行导致漏跑；补跑时 12-09 覆盖 89.40% → 退 12-04 → no_new_effective_date |
| — | 12-10 12:44 | **1.0.3** | manual（部署验证） | skipped | `coverage_below_publish_threshold`，89.42%，**不冒充自然窗口** |
| 4 | 12-10 21:30 | 1.0.3 | auto | **PENDING** | 新版本首个自然窗口 |
| 5 | 12-11 07:30 / 21:30 | 1.0.3 | auto | **PENDING** | |

**连续合格交易日：0/3（从 12-10 21:30 起重新起算）**。12-09 07:30 的成功属于 rc13，不并入新版验收；12-09 21:30 与 12-10 07:30 永久保留为失败/漏跑记录，不改写。

### 18A.3 部署后状态快照（12:52 只读）

- 容器：`fundana-api` / `fundana-scheduler` 均 `fundana:1.0.3` `sha256:709bc960…`，healthy，RestartCount 0。
- schema 0055 / 78 表 / generation 96 `25b882d696c04f74851e5d525a0e75fa` / nav=metric 2026-12-08。
- `fund_metric` end_date：12-08 **70,416** / 12-04 4,437 / null 315；`fund_metric_invalid` 296,100。
- 12-09 净值 7,817 行；证据 `change` 5,398 / `provider_dated` 2,362 / NULL 57；`flat_unproven` 0。
- 缺口：未解决 3,377 → 按 state 分类 due 387（historical 156 / missing 135 / never 96）、not_due 1,157、not_expected 1,824。
- `daily_lock` fence 5，run `20261210T124419-daily-44371a`，12:44:19 取锁 / 12:48:08 释放（正常）。
- 备份：迁移前状态包 PROTECTED；部署后自动备份将由 21:30 轮触发（`FUNDANA_BACKUP_DIR=/backup`，最小间隔 20h）。

---

## 19. Stage 6.7：1.0.4 / 1.0.5 部署与 12-10 21:30 前状态（2026-12-10 15:05）

### 19.1 部署台账

| 时刻 | 动作 | 证据 |
| --- | --- | --- |
| 13:56–14:00 | 提交 `c66bd2e` 并 push | 远程 `lebond2021/fundana.git` |
| 14:00 | 迁移前状态包 `backups/prod-pre104/20261210T140017-pre-1.0.4` | 8,451,263,349B / 27min / `verify` ok / PROTECTED |
| 14:20 | 构建 `fundana:1.0.4` `sha256:702144ca…` | 宿主 1,349/12 OK；镜像内 1,350/12 OK |
| 14:40 | 停 scheduler → `.env` 固定镜像 → `compose up -d --no-build api` | api healthy；7 接口 6×200 + health/daily 503（scheduler 停，预期） |
| 14:42:13–14:44:18 | **无 force daily**（trigger=manual） | run `20261210T144213-daily-ea919b` skipped / `deferred_pending_disclosure` / 89.42% / eligible 93.26% / gen 96 保持 |
| 14:44:40–14:44:53 | TX-01 受控融合 | run `…-nav-fuse-d2eb56`：40 只 / inserted 1 / skipped 39 / conflicts 0 |
| 14:48:44 | `force_release` 清掉融合泄漏的日更锁（F-55 现场） | `daily_lock_event` 记 `force_released`，note 写明原因 |
| 14:48:56–14:48:58 | DJ-03 受控融合 | run `…-nav-fuse-e5376d`：213907 / **inserted 509**（2024-11-06…2026-12-09）/ conflicts 0 |
| 14:52 | 提交 `f1c7db8`（锁修复）并 push | 宿主 1,353/12 OK |
| 14:56 | 构建并切换 `fundana:1.0.5` `sha256:87a1cf04…` | 镜像内 1,353/12 OK；134 py 与工作树全等 |
| 14:56:24 | 生产验证锁释放 | dry-run 融合后 `released_at=2026-12-10T14:56:24`，事件 `released` |
| 14:56:53 | scheduler 恢复 | `slots=07:30,21:30` / `next run at 2026-12-10 21:30:00` / 未重复 07:30 |
| 14:57 | `health/daily` | **200**（warn：run skipped、stall、gap） |

### 19.2 窗口台账（更新）

| # | 窗口 | 结果 |
| --- | --- | --- |
| 1 | 12-09 07:30 | 成功（gen96，rc13） |
| 2 | 12-09 21:30 | 失败（F-37，rc13） |
| 3 | 12-10 07:30 | 漏跑 → 08:00 catch-up `skipped / no_new_effective_date`（F-21） |
| 4 | 12-10 21:30 | **PENDING**（1.0.5 首个观察窗口，15:05 时点未发生） |
| 5–6 | 12-11 07:30 / 21:30 | PENDING |

**连续合格真实交易日：0/3**（自 1.0.5 起算；12-09 07:30 属 rc13 不并入，12-09 21:30 与 12-10 07:30 永久保留为失败/漏跑记录）。

### 19.3 12-10 21:30 观察要点

1. 预期仍 `deferred_pending_disclosure`（12-09 全量 89.42%，12-10 净值尚未披露）——F-56 决策前这是**正确行为**，不是故障。
2. 确认项：① `daily_lock` 是否在 21:40 前 `released_at` 非空；② 心跳 `last_exit` 与 `last_duration_s`；③ 是否出现 `database is locked`；④ 是否重复执行已完成窗口；⑤ 备份是否 `verify` ok。
3. 若连续 3 个窗口都是 `coverage_below_publish_threshold`，`health/daily` 的 `stall` 块应转 warn —— F-54 的验收点。


---

## 20. Stage 6.8（2026-12-10 15:27 → 17:40，生产 1.0.6 → 1.0.7）

### 20.1 时间线

| 时刻 | 事件 | 证据 |
| --- | --- | --- |
| 15:27 | 开工只读基线：1.0.5 / schema 0055 / gen96 / nav 12-08 / 12-09 候选 89.42% | `docker inspect`、`publications/current` |
| 16:19 | 停 api + scheduler；备份命令漏 `--entrypoint python` → 镜像 ENTRYPOINT 起 serve，**0056–0058 在无预先备份、维护窗外自动迁移** | 容器 `optimistic_buck`，已 `docker rm -f` |
| 16:20–16:26 | `bootstrap --migrate` 复核：无新增迁移（幂等） | 输出「无待应用迁移」 |
| 16:27–16:53 | 补救保护点 `backups/prod-pre106/20261210T162718-pre-1.0.6`：8,464,351,105 B、schema 0058、gen96、quick_check ok、reports↔DB 一致、卷外 | `backup` 日志 + `verify` ok=true |
| 16:40 | `repair-metrics --as-of 2026-12-08 --contract fundana-risk-2026.12.1`：recomputed 8,394 / failed 0；旧契约 296,100 行归档 `fund_metric_invalid` | `fund_metric` 契约分布 |
| 16:50 | 迁移前后比对：表 73 → 77（+4 表、删 0），行数差异全部可解释 | `stage68/migration_diff_result.json` |
| 17:02 | 1.0.6 上无 force daily `20261210T170855-daily-1cacb2` → `skipped / coverage_below_publish_threshold`（89.44% < 90%） | run 表 + run_context |
| 17:09 | 该 run 在 17:09:12 被终止，最终 status 记为 `skipped`（非 abandoned），`daily_lock.released_at=2026-12-09T17:09:12`（fence 11）→ 心跳/释放无泄漏 | `run` + `daily_lock` 表 |
| 17:12 | 修 `daily.publish_gate()`；构建 `1.0.7-rc1` → 定版 **1.0.7** `sha256:7a72ea02…`（141 文件与工作树全等） | `docker images` + sha 比对 |
| 17:14 | `compose up -d --no-build api scheduler`（同 ID、healthy、RestartCount 0） | `docker ps` |
| 17:14–17:18 | 无 force daily `20261210T171416-daily-177d1d` → **success 237.3s**，24/24 阶段 ok | run_stage |
| 17:18 | **generation 97** `908d533c…`、run `20261210T171730-screen-b1afd9`、context `16af610b…`、nav = metric 12-09 | `publications/current` |
| 17:19 | `publish_verify` ok / problems []；`verify --db` ok（pointer/state/db 一致，248 文件） | 两条 verify 输出 |

### 20.2 窗口台账（更新）

| # | 窗口 | 结果 |
| --- | --- | --- |
| 1 | 12-09 07:30 | 成功（gen96，rc13）—— 第五阶段旧验收 |
| 2 | 12-09 21:30 | 失败（F-37，rc13）—— 第五阶段旧验收，永久保留 |
| 3 | 12-10 07:30 | 漏跑（宿主未运行，F-21）→ 08:00 catch-up `skipped / no_new_effective_date`，**不计入** |
| 4 | 12-10 12:44 | `skipped / coverage_below_publish_threshold`（候选 89.42%，1.0.5 行为） |
| 5 | 12-10 14:42 | 同上（1.0.5 行为） |
| 6 | 12-10 17:14 | 成功（手动，无 force）→ gen97（1.0.7 首次发布） |
| 7 | 12-10 21:30 | **PENDING**（报告截止 17:40） |
| 8–9 | 12-11 07:30 / 21:30 | PENDING |
| — | 12-12 | 周六，**不计交易日** |

**1.0.7 连续合格真实交易日：0 / 3**（从新版本首个真实窗口重新起算；旧 rc13 的 1/2 与 0/3 不并入）。

### 20.3 事故记账（INC-20261210-1619）

- 性质：**非计划内生产变更**（操作事故），非代码缺陷；后果 = 结构迁移在维护窗外执行、当时无预先备份。
- 实际影响：迁移 0056/0057/0058 仅加表/加列 + 建索引，**无行级修改**；容器无端口映射、无外部请求；迁移幂等（事后复核无新增）。
- 补救：①立即建立含 raw 的保护点并 `verify`；②修复 entrypoint 无条件起 serve 的根因并加单测；③按「计划内 / 非计划内」分别记账。
- 反向收益：这次事故暴露的入口缺陷若不修，后续任何 `docker run` 运维命令都可能复制同样后果。

### 20.4 12-10 21:30 观察要点（1.0.7 首个自动窗口）

1. 预期：若 12-10 净值多数已披露，`coverage_below_publish_threshold` 不一定出现；若到期覆盖率 ≥ 97% 且全量 ≥ 88%，应自动发布 gen98（无 force）。
2. 必须确认：① `trigger=auto`；② `daily_lock.released_at` 非空；③ `run_with_beat` 心跳连续（无 5 分钟以上空档）；④ publication `nav_as_of` 前进到 12-10 或 12-09（不得回退）；⑤ `publish_verify` ok；⑥ 自动备份 `verify` ok；⑦ `health/daily` 的 `stall` 块状态。
3. 若又是 `skipped`，必须能逐只解释被排除的基金（§5.1 要求），不能只看总数。

## 21. Stage 6.9（2026-12-10 17:55 → 19:40，生产 1.0.7 → 1.0.9 → 1.0.10）

### 21.1 时间线（全部为实际发生时间）

| 时间 | 动作 | 结果 |
| --- | --- | --- |
| 17:55 | 开工取证：Git HEAD / 镜像 / schema / gen97 / 表清单 | `7b4d739`、`1.0.7`、0058、gen97，工作树干净 |
| 18:29 | `docker stop fundana-scheduler`（维护窗口开始） | 停写，无并发写入 |
| 18:29–18:59 | 状态包 `backups/20261210T182952-pre-1.0.8` | 8,292,167,680 B，`valid: true`、`quick_check: ok`，**不含 raw**（代码级变更，无 schema 迁移） |
| 18:59 | manifest 校验（F-58 首次实测） | `published_nav_as_of` / `db_latest_nav_date` 均 2026-12-09，`nav_as_of_source=published`，schema 0058，gen 97 |
| 19:05 | 部署 **1.0.9**（`sha256:16953768…`，提交 `304f122`） | 双容器 healthy；`healthz` / `meta/boards` / `screen/thresholds` / `rankings` / `publications/current` 全 200 |
| 19:18 | 构建 **1.0.10**（`sha256:fade9200…`，提交 `8fc5832`） | 镜像内 1,451 tests OK / 12 skipped / 144.6 s；138 个 .py 与工作树 sha256 全等 |
| 19:24 | 部署 1.0.10 | 双容器 healthy；`/api/v1/meta/multisource` 200 |
| 19:30–19:36 | 多源 dry-run（TX 40 只 / DJ 10 只） | TX inserted 0；DJ inserted 2（2025-12-30）；均写 `fusion_event(dry_run=1)` |
| 21:30 | 1.0.10 首个自动窗口 | **PENDING**（本记录截止 19:40） |

### 21.2 部署前保护与回退能力

- **恢复点**：`pre-1.0.8`（schema 0058 = 当前 schema），有效且已校验。本轮 1.0.9 / 1.0.10 均**无 schema 变更**，故不需要新的迁移前恢复点；这符合 §14.2「备份成功后发生重大数据变化才需重新评估恢复点」——本轮没有重大数据变化（多源为 dry-run，未写 canonical 净值）。
- **回退镜像**：1.0.7（上一生产版本）、1.0.6、1.0.5、1.0.2 全部保留；`.env.bak-1.0.9` 保留了切 1.0.10 前的配置。
- **未做的事（明确记录）**：没有为新 schema 复证恢复链路（本轮无新 schema）；没有把 16:27 的事故后保护点当作迁移前恢复点。

### 21.3 迁移守卫的实际行为（§14）

1.0.10 启动时 `prepare_schema(cfg)` 读 `pending_migrations` = 空（已 0058）→ 直接放行，未触发 `SystemExit(3)`。这意味着**正常部署链路没有被新守卫误伤**，这是必须验证的一条：守卫只在"有未应用迁移且未显式授权"时拦截。

若下一轮引入 0059，启动流程必须改为：`docker compose run --rm api python -m fundana migrate` → 验证 → 再 `up -d`。**不允许**靠设 `FUNDANA_AUTO_MIGRATE=1` 让 serve 自动迁移绕过维护窗口。

### 21.4 12-10 21:30 观察要点（1.0.10 首个自动窗口，19:40 仍 PENDING）

1. 预期：若 12-10 净值多数已披露 → 到期覆盖率 ≥ 97%、全量 ≥ 88% → 自动发布 gen98（无 force）。
2. 必须确认：① `trigger=auto`；② `daily_lock.released_at` 非空；③ 心跳连续（`run_with_beat`，无 5 分钟以上空档）；④ publication `nav_as_of` 前进到 12-10 或 12-09，**不得回退**；⑤ `publish_verify` ok；⑥ 自动备份 `verify` ok；⑦ `health/daily` 的 `stall` 块状态；⑧ `coverage.due_basis_mix` 里 `carryover_missed` 是否按预期出现（F-60 首次进入生产链路）。
3. 若又是 `skipped`，必须能逐只解释被排除的基金（§5.1），不能只看总数。
4. `multi_source` stage 应出现且 `status=ok`（两源均 `enabled=False`，预期"零请求、零写入"）。

### 21.5 本轮不改变验收计数

- **1.0.7 连续合格交易日 0/3**（17:14 的 gen97 是手动发布，不计入）。
- **1.0.10 自 19:24 起重新起算，当前 0/3**。
- 12-12 周六不计交易日；12-14 是否交易日按真实日历确认，不无故遗漏。
- 旧 rc13 的失败记录（12-09 21:30 失败、12-10 07:30 漏跑）**永久保留**，不因版本升级而重写。



## 22. Stage 6.10 生产窗口与部署记录（2026-12-10 21:30 → 23:2x）

### 22.1 12-10 21:30 窗口（1.0.10，合法跳过）

| 项 | 值 |
| --- | --- |
| run_id | `20261210T213001-daily-d4c52e` |
| 时间 | 21:30:01 → 21:33:59（238s） |
| status | **skipped**（`coverage_below_publish_threshold`） |
| nav_date | 2026-12-10（candidate 88.64%，eligible 92.38%，universe 8,742） |
| 门禁 | 当时为 1.0.10，**只有旧 90% 线**；88.64% < 90% → 不发布；notes 里的 `coverage_policy_blocked_by=["due_coverage_below_97"]` 来自新策略快照，二者同时记录 |
| publication | 保持 gen97 / nav 2026-12-09 |
| multi_source | 两源 `skipped: disabled`（镜像内 config 尚无 multi_source 段） |

这是**合法跳过**：数据不满足发布资格时保持当前 publication，不用 force 制造成功。

### 22.2 12-10 23:08 手工触发的第一次试点档发布（gen98）

| 项 | 值 |
| --- | --- |
| run_id | `20261210T230800-daily-0464e5`（notes `types=bond force=False trigger=manual`） |
| 时间 | 23:08:00 → 23:12:54（295s） |
| status | **success** |
| 运行上下文 | `62e958de536df62c5e8fb566743f2632`，nav_as_of 2026-12-10 |
| 覆盖（pilot 档） | 全量 7,749/8,742 = **88.64%** ≥ 88%；到期 7,713/7,932 = **97.24%** ≥ 97%；`mode=active_pilot`、`qualified=true`、`blocked_by=[]` |
| 其它覆盖读数 | expected_disclosure 7,693/7,818 = 98.40%；usable 8,324/8,742 = 95.22%；overdue 130/8,273 = 1.57%；due_basis_mix calendar 7,818 / carryover_missed 5 / conservative_class 109 / lifecycle_pending 360 / not_due_calendar 450 |
| screen | `20261210T231210-screen-c5bc91`：universe 8,720、base_pass 3,075、formal 153、published 44、locked 14、watch 106、rookie 93、core 43、core10 10、long 20、stable 33、enhanced 11 |
| 发布 | **generation 98** `a50fdb160e504062ba9a61c814aa79ac`，nav 2026-12-10，`publish_verify` ok、problems [] |
| tracker | 新增 0 / 保持 40 / 回归 4 / 退出 4（prev gen97） |
| 关键意义 | **这是 active_pilot 双门禁第一次在生产真正放行**（全量 88.64% 未过旧 90% 线，靠到期 97.24% 通过试点档），同时证明 1.0.12 的 `coverage_policy.gate_decision` / `daily.publish_gate` / `_manual_publish_gate` 三处口径一致 |

**必须如实标注的三点**：① 该发布 `trigger=manual`，**不计入自然窗口验收**；② 它发生在 1.0.12（23:12），随后 23:2x 部署 1.0.13，故 1.0.13 的自然验收从 12-11 起算；③ 21:30 与 23:08 的差异来自采集时点 —— 21:30 时 12-10 净值尚未采全（到期覆盖不足 97%），23:08 时已补上，**不是门禁标准变化**。

### 22.3 1.0.13 部署（23:2x）

- 镜像 `fundana:1.0.13` = `sha256:c11b983ef4332ca65c054d533b036038d6e57a502d92b4bc1c0c21d3c42058d2`，GIT_SHA `fc7e899`，含 F-68 修复与 `multi_source.dj_nav{enabled:true,dry_run:true,limit:10}`。
- 无新增迁移（schema 仍 0059），因此**未**新建迁移前保护包；最近保护点仍是 `backups/20261210T220640-pre-1.0.11`（8,662,817,855 B，verify ok）。
- `docker compose up -d api` → `fundana-api` Up healthy on 1.0.13；`/api/v1/healthz` ok / tables 77。
- scheduler 仍处停止状态，待 DJ 验证完成后启动，由 12-11 07:30 自然窗口执行真实定时链路。

### 22.4 收尾：1.0.14 / 1.0.15 部署与家族数据修复（2026-12-10 23:28–23:52）

| 时间 | 动作 | 证据 |
| --- | --- | --- |
| 23:28 | `fundana:1.0.14`（`sha256:2c67a6d571…`，GIT_SHA 3be10a8）替换 1.0.13；api/scheduler 双双 healthy | `docker ps`、`/api/v1/healthz` ok / tables 77 |
| 23:28 | scheduler 从 Exited 恢复为 Up（1.0.14） | 容器状态 |
| 23:44 | `fundana:1.0.15`（`sha256:b2ccb91a2f20…`，GIT_SHA ffa9984，含 445 家族补齐）上线 | `docker ps` 两容器 healthy |
| 23:52 | 生产执行 `identity.repair_family_consistency`：`families_backfilled 445` / `families_recounted 5,313` / `primary_flags_changed 0` | 输出：家族 5,313、成员 9,215、缺失家族 0、is_primary 5,313 |

**没有迁移、没有重发布**：1.0.14 与 1.0.15 均无 schema 变更（仍是 0059），故未新建保护点；最近保护点仍为 `backups/20261210T220640-pre-1.0.11`（8,662,817,855B，verify ok）。

**自然调度验收**：1.0.15 是今晚最终运行版本。2026-12-10 的三个 run（21:30 skipped、23:08 manual、23:20 manual）都不计入；12-11 07:30 为第 1 个观察窗口。当前 **0/3**（政策试点 0/5）。


---

## 23. Stage 6.11 生产运行与部署记录（2026-12-11 08:11 → 11:05）

### 23.1 自然窗口（1.0.15 上的真实触发）

| 时刻 | run_id | 镜像 | 结果 | 关键字段 |
| --- | --- | --- | --- | --- |
| 2026-12-10 21:30:01 | 20261210T213001-daily-d4c52e | 1.0.15 | **skipped** | reason=coverage_below_publish_threshold；candidate 88.64%、eligible 92.38%、blocked_by=["due_coverage_below_97"]、published_nav_as_of 12-09 |
| 2026-12-11 07:30:00 | 20261211T073000-daily-62d1fd | 1.0.15 | **success**（trigger=auto） | nav 12-10、pub 19d13f5a / gen100；freshness.nav.effective_date=2026-12-04（95.09%）、max_coverage 88.88%、universe 8,742 |
| 2026-12-11 07:37:40 | 20261211T073740-fuse-65b5b9 | 1.0.15 | success | notes=daily |
| 2026-12-11 07:38:02 | 20261211T073802-screen-2e8975 | 1.0.15 | success | L8R=11，到达 L8+ 共 215 |
| 2026-12-11 07:38:46 | 20261211T073846-maintenance-890afe | 1.0.15 | success | tasks=profile,fee,manager |

21:30 的 skip 是**新双门禁在真实日期上生效**的证据（不是旧 90% 门禁）；07:30 的 success 是**靠 12-04 回退日**放行 —— 两者合起来说明 F-78（覆盖率与 nav_as_of 不同源）必须在下一阶段裁决。

### 23.2 手工运行（不计入自然验收）

| 时刻 | run_id | 内容 |
| --- | --- | --- |
| 12-10 23:08 / 23:20 | 20261210T230800-daily-0464e5 / 20261210T232038-daily-de29ef | 两次 daily（force=False、trigger=manual）→ gen98 / gen99，nav 均 12-10，实质内容相同（F-69 样本） |
| 12-10 23:28:35 / 23:28:47 | 172067 / 8a589e | nav-fuse DJ **dry_run**，10 只、inserted 40、skipped 8,921、conflicts 0 |
| 12-11 09:32:45 | 20261211T093245-holdings-repair-577319 | 持仓重采批 1：1,207 只、ok 1207、rows 47,248 |
| 12-11 09:47:08 | 20261211T094708-holdings-repair-0ff40e | 持仓重采批 2：1,220 只、ok 1220、rows 70,304 |
| 12-11 10:02:29 | 20261211T100229-corporate-actions-9e6009 | 事件回填首轮：149 只、events 519 |
| 12-11 10:17:10 | 20261211T101710-corporate-actions-e4b0d7 | 事件回填二轮（恒等式分支）：events 701、inserted 182 |
| 12-11 10:08:31 / 10:09:21 | fees-recompute ×2 | 8,644 只重算赎回费派生字段 |
| 12-11 10:27:37 / 10:28:18 | lifecycle-sync fa47cb / 87be37 | **两次失败**（列名不符 / 输出路径权限），进程退出前无数据写入 → 已标 abandoned 并写 abandon_reason |

### 23.3 部署与迁移

| 时刻 | 动作 | 证据 |
| --- | --- | --- |
| 08:58–09:30 | 保护点 backups/pre1016-holdings/20261211T085850-pre-1.0.16-holdings-repair：valid、quick_check ok、nav_rows 10,460,360、含 reports+raw、PROTECTED（标签 pre-1.0.16-holdings-repair） | verify 输出 |
| 09:0x | 1.0.17 部署（sha256:245c9a0c…），迁移 0060_publish_revision + 0061_corporate_action，表 77→79 | bootstrap --migrate 输出 |
| 10:20 | 0062_split_factor_shares 应用（split_factor 反转为份额倍数） | db.migrate 返回 ["0062_split_factor_shares.sql"] |
| 10:26 | 0063_fund_lifecycle 应用（新表 fund_lifecycle_state），表 82 | db.migrate 返回 ["0063_fund_lifecycle.sql"] |
| 10:45 | **1.0.18 部署**（sha256:de1da6d1f3d91cfb8f44f8da761ba0b32fb88fa1314527606095f769cd851a41，GIT_SHA 6155e5d）；api/scheduler 双双 healthy | docker ps |
| 10:47 | 生产状态核对：generation 100、schema_migration 63 条、表 82 | 只读探针 |

**流程偏差（记入 F-80）**：0062/0063 与三次数据修复都在 08:58 保护点之后执行，没有新建保护点。恢复路径存在（持仓可重采、事件可从 raw/pingzhongdata 重算、费用为纯派生），但违反 AGENTS.md §9 的"重大数据修改前先建匹配保护点"。

### 23.4 自然验收计数

- 1.0.18 从 **2026-12-11 10:45** 起算，当前 **0/3**（12-11 21:30 为第 1 个观察窗口；12-12/12-13 周末不计）。
- 政策试点（ACTIVE_PILOT）**0/5**：12-10 21:30 skipped 不计，12-11 07:30 是 1.0.15 且靠回退日放行，不计。
- 12-11 07:30 的 gen100 与 12-10 的 gen98/gen99 都**不是** 1.0.18 自然运行。

### 23.5 回归

- 宿主：1,541 tests / 12 skipped / OK / 156.9s。
- 镜像 fundana:1.0.18：1,541 / 12 / OK / 172.5s。
- 本轮新增测试文件：test_stage611_fees（6）、test_stage611_corporate（8）、test_refcalc（8）、test_stage611（6）、test_publish_signature 重写（21）。

## 24. Stage 6.12 生产窗口与部署记录（2026-12-11 13:40 → 14:52，生产 1.0.18 → 1.0.19）

### 24.1 停写与恢复点

| 时刻 | 动作 | 结果 |
| --- | --- | --- |
| 13:40:56 | 以 1.0.18 打 PROTECTED 恢复点 | `backups/20261211T134800-pre-1.0.19/20261211T134056-pre-1.0.19`，9,139,521,162B，含 raw，schema 0063，generation 100，nav_rows 10,460,360，funds 9,215，quick_check ok，consistency 全 true |
| 13:40–13:52 | `docker compose stop api scheduler` | 停写窗口开始 |
| 14:09:25 | `backup --verify` + `--protect` | `recovery_point` 首行写入：verified=1、protected=1、includes_raw=1、total_bytes 与包一致 |
| 首次备份失败 | 缺 `-v fundana-reports:/app/reports:ro` | consistency reports_empty=true，产出 FAILED 包 9,069,242,334B；已删除该目录与游离容器，未计入保留 |

### 24.2 迁移被自己的守卫拦住（真实失败，非演练）

`docker run … -m fundana migrate --apply --backup-root /backups/20261211T134800-pre-1.0.19` 返回 `{"blocked":"recovery_ledger_unavailable"}`，尽管恢复点就在磁盘上。两条根因：

1. `fundana/backup.py::create` 先写 manifest 再 `protect()`，`protected` 只存在内存，manifest 里是 false；`includes_raw` 从未写过。
2. `guards.scan_backups` 只扫 root 直接子目录，而 `--out` 传父目录时实际包多一层时间戳。

修复（提交 `9f4d35e`）：新增 `guards.manifest_facts` 同时读 manifest / artifacts / paths.raw / PROTECTED 标记 / db 子对象；`scan_backups(root, depth=2)`；`backup.create` 把 manifest 写入挪到 protect 之后并落盘 `includes_raw`。重建镜像 `fundana:1.0.19 = e4363c43…`（GIT_SHA 9f4d35e）。

### 24.3 迁移与切换

| 时刻 | 动作 | 结果 |
| --- | --- | --- |
| 14:22:13 | `migrate --apply` 重试 | risk=**high**，basis=**disk_manifest_bootstrap**，applied `0064_coverage_evidence_and_guard.sql`，`ledger_backfill {"scanned":1,"recorded":1}`，schema_migration 63 → **64** |
| 14:23 前后 | `.env` 切 `FUNDANA_IMAGE=fundana:1.0.19` / `FUNDANA_IMAGE_ID=sha256:e4363c43…` + `compose up -d` | api / scheduler 均 fundana:1.0.19，healthy |
| 14:52 | 复核 | 两容器 Up 25m healthy；`schema_migration` 64 行 |

窗口合计约 **43 分钟**（13:40 备份起 → 14:23 起服），短于 D-2 批准的 180 分钟。

### 24.4 部署后端点验证

| 端点 | 结果 |
| --- | --- |
| `/api/v1/healthz` | ok，82 表 |
| `/health`、`/healthz` | **404**（不存在，勿再当健康检查用） |
| `/api/v1/coverage/status` | schema coverage-evidence-2026.12.2；nav_as_of 2026-12-10；coverage_as_of **null**；qualified **false**；status **unverified**；blocked_by `["coverage_evidence_missing"]`；generation 100；publication 19d13f5a…；run 20261211T073802-screen-2e8975；note「该上下文建于 0064 之前，没有冻结覆盖证据」 |
| `/api/v1/publications/current` | 其 `meta.coverage` 已带同一份覆盖状态 |
| `screen_run` 表 | 0064 新增的 `coverage_as_of` / `coverage_evidence_id` / `coverage_pct` 三列存在，历史 4 行均为 null（正确：这些 run 发生在 0064 之前） |

**结论**：F-78 的"没有同日证据就不许宣称合格"在生产上第一次真的生效了 —— 端点对当前 publication 明确回答 unverified，而不是拿 12-04 的 95.09% 冒充 12-10。

### 24.5 UI 部署后实拍

10 张真实浏览器截图（1440×900 / 390×844）落在 `audit/ui/stage612/deployed/`，实测要点：

- 概览副标题：`候选池 9,215 只 · 正式净值日 2026-12-10 · 状态：证据未就绪（无冻结覆盖证据） · 指标日 2026-12-04 · run … · generation 100` —— 数据状态改读 `/api/v1/coverage/status`，不再是静态文案。
- 移动端 390 宽：overview / rankings / research 三路由 `scrollWidth=390`、无缩放。
- `#/fund/999999`：显示空态 + 三个动作按钮，不再裸错误码。
- 研究页：11 只正式 + 398 只观察池，`<code>` 已正常渲染。

### 24.6 自然验收计数

- **1.0.19 从 2026-12-11 14:22 起算**（0064 应用完成、容器随后启动），当前 **0/3**；12-11 21:30 为第 1 个观察窗口，12-12/12-13 周末不计。
- 政策试点 ACTIVE_PILOT **0/5**：12-10 21:30 skipped、12-11 07:30 靠回退日放行，均不计。
- **本轮没有产生新 publication**：generation 仍 100（`19d13f5a71a5469fa7a93078370b418a`），nav/metric 均 2026-12-10。
- 旧计数作废：1.0.18 从 10:45 起算的 0/3 因版本被替换而失效，不是"继续累计"。

### 24.7 资源清理（收尾）

| 项 | before | after | delta |
| --- | --- | --- | --- |
| 宿主可用磁盘 | 372,253,921,280B | **482,741,153,792B** | **+110.5GB** |
| `backups/` | 147,654,209,129B | **60,861,366,973B** | −86.8GB（删 11 个包） |
| `audit/` | 8,452,665,366B | **260,778,475B** | −8.19GB（删 stage65/bk_conc 库副本） |
| fundana 镜像标签 | 5 | **2**（1.0.19 + 1.0.18） | −3 |
| build cache | 28.37GB | 26.08GB | −2.29GB（`builder prune`） |

保留包与理由：`pre-1.0.19`（0063 当前保护点）、`pre1016-holdings`（0059 数据修复前）、`pre-1.0.11`（0058）、`pre-1.0.8`（0058）、`prod-pre106`（0058 事故点）、`20261211T074346-daily`（0059 日常）、`20261210T080503-daily`（0050 历史）。全机 Local Volumes 64 个/44.6GB 未动 —— 不属于本项目，按 AGENTS.md §5 不碰。

### 24.8 回归

- 宿主：**1,570 tests / 12 skipped / OK / 181.1s**。
- 镜像 fundana:1.0.19：**1,570 / 12 / OK / 200.5s**。
- 本轮新增：`tests/test_stage612.py`（30 例：覆盖证据四状态、commit 三态、ManifestFacts 6 例、retention 计划、guard 分级）。

---

## 25. Stage 6.13 生产验收记录（2026-12-11 15:05 → 17:40 +08:00）

### 25.1 变更清单

| 项 | 内容 | 时刻 |
| --- | --- | --- |
| 代码 | 7 个提交 `9916662`…`0e9fdca`（datasets / coverage / guards / ui / readme / buyable / version） | 15:05–16:34 |
| 镜像 | `fundana:1.0.21` → `fundana:1.0.22`（`sha256:2404fe12…`，GIT_SHA `0e9fdca`） | 16:39 构建完成 |
| Tag / Release | `v1.0.22`（annotated，对象 `6a73a72c…`）+ GitHub Release **prerelease**、0 资产 | 16:45 / 16:47 |
| 部署 | `.env` 切 1.0.22 → api `--force-recreate` → scheduler 二次 `--force-recreate` | 16:51 |
| 迁移 | 无（`fundana migrate` 预检 `risk none`、`pending []`） | 16:44 |

### 25.2 部署前后状态

| 项 | before（1.0.21） | after（1.0.22） |
| --- | --- | --- |
| healthz `code_version` | `0.1.0`（更早镜像）；1.0.21 起为 `1.0.21` | **`1.0.22`**，`tables 82`，`status ok` |
| 容器 | api + scheduler 1.0.21 healthy | api + scheduler 均 1.0.22 healthy |
| schema / generation | 0064 / 100 | 0064 / **100（未变）** |
| nav / metric | 2026-12-10 / 2026-12-10 | 同（未发布） |
| 榜单 | bond_stable 33 行，`可申购` 列全 null | 33 行，前 5 行 `可申购`、`buyable_as_of 2026-12-11` |
| 覆盖 | `/coverage/status` unverified | 同（未伪造） |

### 25.3 生产验证命令与结果

| 检查 | 结果 |
| --- | --- |
| `curl /api/v1/healthz` | ok / 82 表 / `1.0.22` |
| `curl /api/v1/rankings?board=bond_stable` | total 33、`nav_as_of 2026-12-10`、`buyable_state confirmed_yes` ×5 |
| `curl /api/v1/funds/472007` | `buyable_state confirmed_yes`、annual_dec 0.029136、mdd 0.0014995 |
| `curl /api/v1/meta/datasets` | 10 项，`as_of` 覆盖净值/指标/池/运行/报告/覆盖/持仓/费率/前瞻 |
| `curl /api/v1/coverage/status` | gen100 / `unverified` / `coverage_evidence_missing` |
| 前端 | `http://127.0.0.1:8091/` 200；24 张截图全部在 1.0.22 上重拍 |

### 25.4 0064 恢复演练（本轮完成）

| 项 | 结果 |
| --- | --- |
| 恢复包 | `backups/20261211T1535-stage613-drill/20261211T153326-stage613-drill`（schema 0064 / gen 100） |
| 耗时 | `restore_s 1124.6`（db_copy 960.5 / reports 3.6 / raw 1.4） |
| 内容 | report_files 9,311；raw_files 3,929（134,109,147B） |
| 启动 | healthz 200；`restart_to_healthy_ms 4724`；需 `--user 0` 修属主 |
| 语义 | 6 项全过（82 表 / 覆盖 / 数据集 / publication / 榜单+buyable / 单基金指标） |
| verify | `--db` ok；files.problems 0；gen 100、`19d13f5a…`、nav/metric 12-10 |
| 清理 | 演练容器与卷已删；脚本保留在 `stage613/` |

### 25.5 自然验收计数

- **1.0.22 从 2026-12-11 16:51 起算，当前 0/3**；12-11 21:30 为第 1 个窗口，12-12/12-13 周末不计。
- 政策试点 ACTIVE_PILOT **0/5**：仍需连续 5 个真实日满足 88/97 双门并带冻结证据。
- 本轮**未产生新 publication**：generation 仍 100。
- 1.0.19（14:22 起算）的计数随版本替换作废，不累计。

### 25.6 资源（收尾实测）

| 项 | 值 |
| --- | --- |
| 宿主磁盘 | 953G 总 / 525G 用 / **429G 可用** |
| 镜像 | 38 个 / 10.44GB；fundana 仅 1.0.22（当前）+ 1.0.21（回滚） |
| 容器 | 10（运行 6；本项目 api + scheduler） |
| 卷 | 64（活跃 5；本项目 fundana-var / fundana-reports） |
| 备份 | 8 包 / 70,000,915,922B（66G） |
| 构建缓存 | 28GB（未全局 prune） |
| 开工基线 | **未记录**，本轮 delta 不可信（§15 第 11 条） |

### 25.7 回归

- 宿主：**1,600 tests / 12 skipped / OK / 182.8s**。
- 镜像 1.0.22：**1,600 / 12 / OK / 193.8s**。
- 本轮新增：`tests/test_release_version.py` 6 例、`tests/test_stage613.py`（datasets / coverage 五分类 / guard_write）、`tests/test_stage612.py` 由 30 例扩到含 `_attach_buyable` 3 例。

### 25.8 事故与偏差

| 项 | 内容 |
| --- | --- |
| `compose start` 沿用旧镜像 | scheduler 首次启动仍 1.0.21（`up -d` 未生效），二次 `--force-recreate` 修正；记为 F-89，写入 Release 与 `docs/OPERATIONS.md` |
| Release 的 Latest 标识 | `--latest=false` 对唯一 Release 无效，改用 `--prerelease` 才符合「非稳定版」语义 |
| 报告生成链 | `stage612.corporate_actions_announcement` 全 null 而正文写「10 只匹配」，本轮标 SUPERSEDED 并用公告级证据重建 20 条 |
| 历史备份 | `prod-pre102/103/104` 已删且不可恢复，如实登记为不可追溯 |
---

## 26. Stage 6.14 自然窗口与部署记录（2026-12-11 22:45）

### 26.1 自然窗口逐次记录

| 窗口 | run_id | 状态 | 耗时 | 到期覆盖 | 全量覆盖 | 说明 |
| --- | --- | --- | --- | --- | --- | --- |
| 12-10 21:30 | `20261210T213001-daily-d4c52e` | **skipped** | 238s | 92.38% | 88.64% | `blocked_by=due_coverage_below_97`，受控跳过 |
| 12-11 07:30 | `20261211T073000-daily-62d1fd` | **success** | 526s | — | 88.88% | `trigger=auto`，产生 **gen100** `19d13f5a…`；freshness effective_date 仍是 2026-12-04（旧 90% 路径） |
| 12-11 21:30 | `20261211T213000-daily-4351d5` | **failed**（记账缺陷） | 197s | **95.77%**（8,020/8,374） | 92.78%（8,111/8,742） | 采集已完成，被 policy 拦下却记 `no_effective_nav_date` → F-91，1.0.26 已修为 `controlled_skip` |

**F-95 证据**：12-11 是周五，weekly 465 只进入到期分母（covered 442），到期池从 12-10 的 7,933 涨到 8,374 → 到期覆盖率被拖到 95.77%，结构性不可达 97%。

### 26.2 部署记录（本轮 1.0.23 → 1.0.26）

| 版本 | 镜像 SHA | 部署时刻 | schema | 备注 |
| --- | --- | --- | --- | --- |
| 1.0.23 | `sha256:23249271fc95…` | 12-11 约 19:30 | 0064 | P0 榜单列错位修复 |
| 1.0.24 | `sha256:3956dc132b87…` | 12-11 约 21:00 | 0065 | 评估台账 + 前瞻留痕迁移 |
| 1.0.25 | `sha256:d1415779e927…` | 12-11 约 22:10 | 0065 | F-83 成立日兜底 |
| **1.0.26** | `sha256:e36667f89a2162e3e7053cc565340c7880e4a96d79f8177336fbc1cd2514ce60` | **12-11 22:42:02** | 0065 | F-91 / F-92 / F-93 |

- 每次部署均先 `docker exec fundana-api python -m fundana migrate` 评估（1.0.23/1.0.25/1.0.26 返回 `risk none / pending []`，1.0.24 返回 `risk low / applied 0065`）。
- 升级一律 `up -d --no-deps --force-recreate <svc>`（F-89：`compose start` 不换镜像）；api 与 scheduler 各自 recreate。
- 1.0.26 部署后：`/api/v1/healthz` → `{"ok":true,"tables":83,"code_version":"1.0.26"}`；api healthy、scheduler 启动中。

### 26.3 台账对账（D-91）

| 阶段 | 结果 |
| --- | --- |
| dry-run | scanned_packages 8 / ledger_rows 2 / changed 2 |
| apply | applied 2（14:09 包补 `0063_fund_lifecycle.sql`+gen100；drill 包补 `0064_coverage_evidence_and_guard.sql`+gen100，protected 0→1） |
| 二次 apply | changed 0 / unchanged 2（幂等） |
| 读回 | `guard-check` 与台账一致，notes 带 `source=disk_manifest / status=reconciled / previous` |

### 26.4 前瞻重算（F-93）

| 项 | 值 |
| --- | --- |
| 全量重算 | matured 26,862 / not_ready 197,758 |
| 写入修订 | **1,722**（unchanged 222,898 / trail_missing 0） |
| 观测总量 | 201,192，`last_computed_at` 全部填充 |
| 修订性质 | `is_initial 0` / `changed 1,722` / 同日链 0 / reason 全 `cohort_freeze` / transition 全 `matured→matured` |
| 含义 | 6.4% 的「成熟」观测数值会变，最大约 5pp —— matured 不是终值 |

### 26.5 生产验证读数（1.0.26）

| 接口 | 读数 |
| --- | --- |
| `/api/v1/coverage/status` | gen100 / `unverified` / `coverage_evidence_missing` / nav_as_of 2026-12-10 / note「该上下文建于 0064 之前」 |
| `/api/v1/meta/datasets` | nav 12-11 drift / metric 12-10 current（7,757 行）/ coverage `None + unverified + status_reason`（**F-92 已生效**）/ holdings 2026Q3 / fees 2026-12-11T07:40:52 / forward 12-11 |
| `/api/v1/publications/current` | gen100 / gate=warning / assessment `reconstructed + incomplete` |

### 26.6 资源（收尾）

| 项 | 开工（12-11 19:16） | 收尾（22:45） |
| --- | --- | --- |
| 宿主 C: | 953G 总 / **429G 可用** | 953G 总 / **439G 可用** |
| 镜像 | 44 个 / 10.77GB | **19 个 / 8.74GB** |
| fundana 镜像 | 1.0.21–1.0.25 | **1.0.26（当前）+ 1.0.24（回滚）** |
| Build Cache | 32.19GB | 29.78GB |
| 卷 | 64 / 45.04GB | 64 / 45.04GB（未 prune） |

清理动作：`docker rmi 1.0.21 1.0.22 1.0.23` + `docker image prune -f`（1.816GB）+ `docker builder prune -f`（2.41GB）；未触碰他项目容器。

### 26.7 回归

- 宿主：**1,700 tests / 12 skipped / OK / 178.1s**
- 镜像 1.0.26：**1,700 / 12 / OK / 187.5s**
- 新增：`tests/test_stage614_policy_skip.py` 4 例、`tests/test_stage614_datasets.py` 3 例、`tests/test_stage614_ledger.py` 8 例、`tests/test_stage614_assessment.py` 9 例、`tests/test_stage614_totalreturn.py` 13 例、`tests/test_stage614_forward_trail.py` 13 例、`tests/test_stage614_lifecycle_estab.py` 5 例、`tests/test_stage614_ui_schema.py` 8 例、`tests/test_stage614_guards_classify.py` 8 例。

### 26.8 事故与偏差

| 项 | 说明 |
| --- | --- |
| 自然验收起点更正 | 报告 §0.0 曾写「1.0.26 自 22:36 起算」，实际 api 容器启动于 **22:42:02**，以 22:42 为准（22:36 是镜像构建完成时刻） |
| 21:30 窗口 failed | 不是数据失败，是记账缺陷（F-91）；数据实际采集成功（全量 92.78%），门禁按 95.77% 到期覆盖正确拦下 |
| 事件驱动未切换 | 按 §4.3 五条件评估后不满足，交付 shadow + 保持 PARTIAL；不为了「有结论」而切换口径 |
| 周五结构性阻断 | F-95 属口径问题而非采集问题，需下一轮改造 weekly due 窗口 |
### 26.9 已知未健康项（1.0.26 部署后）

| 项 | 状态 | 说明 |
| --- | --- | --- |
| `fundana-scheduler` healthcheck | **unhealthy** | 判据第 4 条读持久化心跳的 `last_exit=1`（12-11 21:30 那轮，即 F-91 误记的失败）；`effective_last_exit()` 只认 `status='success'`，`skipped` 不清零 → 记为 **F-96**，待 D-103 裁决；下一次 exit=0 的日更（12-12 07:30）会自动恢复 |
| `fundana-api` | healthy | healthz `{"ok":true,"tables":83,"code_version":"1.0.26"}`；首页 200 |
| 容器重启策略 | 未触发 | `restart: unless-stopped` 不因 unhealthy 重启，无重启循环 |

## 27. Stage 6.15 生产验收记录（2026-12-12 12:56 → 13:45 +08:00，生产 1.0.26 → 1.0.27）

### 27.1 部署与健康

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 镜像 | `fundana:1.0.27` `sha256:be7f54628e59…` | GIT_SHA `bc842e2`；回滚 `fundana:1.0.26` 在场 |
| schema | 0066 | `ledger_backfill {scanned: 9, recorded: 9}`；healthz `tables: 85` |
| 端口 | 8091 | `docker port fundana-api` = `8091:8091`（`/healthz` 走 8091） |
| `fundana-api` | healthy | `{ok:true, tables:85, code_version:"1.0.27"}` |
| `fundana-scheduler` | healthy | 心跳 slots `07:30,22:50`，next_run 22:50；F-96 的 `last_exit=1` 被 12-12 success 清零 |
| `/api/v1/health/daily` | technical ok / business ok | `consecutive_blocked_windows=0`、`last_run_outcome=success`；顶层 `status=warn` 仅因 gap 块（open 5,796）与 raw_evidence 块（missing 416 / failed 56） |

### 27.2 发布（12-12 是周六，属 catch-up，不计入自然窗口）

| 项 | 值 |
| --- | --- |
| run | `20261212T125636-daily-99fb95`，12:56 触发，13:03:14 success |
| generation | **101** `fa61297bca14475db0201776d3327dfa` |
| context | `fb1f4b9a9d294d31010faafceec68d6b`；screen run `20261212T130215-screen-5606b7` |
| nav_as_of / metric_as_of | 2026-12-11 / 2026-12-11 |
| 覆盖 | full 8,292/8,742 = **94.85%**；due 8,241/8,374 = **98.41%**；legacy 94.85% 全 pass |
| 冻结证据 | evidence_id `42a461ef528b6d4ca0af919b26f42f0b`，status **qualified**，`denominator_sums_ok=true`（首个 qualified 证据） |
| 12-11 提升 | 8,111（92.78%）→ 8,292（94.85%），+181 只 —— F-95 改 22:50 的直接效果 |
| 过期披露率 | 81/8,285 = 0.98% |

### 27.3 生产写操作（受守卫约束下实跑）

| 动作 | 结果 |
| --- | --- |
| `migrate --apply` | applied `0066_corporate_action_gap.sql`；ledger_backfill 9 条 |
| `action-gap --limit 30`（首次） | **被守卫拒绝**：`recovery_point_missing` —— api 容器看不到 `/backup`（F-98） |
| compose api 加 `./backups:/backup:ro` 后复跑 | detected 15 / inserted 15 / repeated 0 / skipped_final 0；signals `{acc_divergence:15}`；queue total 15、`oldest_detected 2026-10-19` |
| `backup-retention --out /backup` | `total 5 / keep 5 / prune 0 / protected_kept 1`，`mode: dry_run` |
| 生产库直写 | **无**（本轮未手工 UPDATE/DELETE 任何业务行） |

### 27.4 窗口台账（12-10 → 12-12）

| 日期 | 窗口 | 结果 |
| --- | --- | --- |
| 12-10 | 07:30 漏跑 / 08:00 skip `no_new_effective_date` / 12:44、14:42 skip `coverage_below_publish_threshold` / 17:14 手动发布 gen97 | 0 个合格交易日 |
| 12-11 | 22:36 起算 1.0.26；21:30 轮被门禁拦下（due 95.77%）→ 记 controlled_skip | 0/3 |
| 12-12（周六） | 12:56 catch-up daily → gen101（94.85% / 98.41% qualified） | **周末不计**；1.0.27 自 12:56 起算 0/3 |
| 12-13（周日） | 未到 | 不计 |
| 12-14（周一） | 07:30 / 22:50 两窗口 | 若 due ≥97% 且有冻结证据 → **1/3** |

### 27.5 备份与恢复点

| 项 | 值 |
| --- | --- |
| 部署前状态包 | `backups/20261212T122759-pre-1.0.27`，8,162,956,038B，`valid=true`/`quick_check=ok`/`reports_vs_db=true`，PROTECTED，point_id `cc12361ecd1537f22f1760355908d713` verified |
| 周期备份 | `20261212T131145-periodic`（`--include-raw`，13:39 完成；db 8,898,314,240B、raw.tar.gz 146,023,873B、reports.tar.gz 73,255,603B；manifest `valid=true`/`quick_check=ok`/`reports_vs_db=true`） |
| 台账回填 | `recovery_point` 已有 schema `0065_forward_revision.sql` / generation 100 |
| 遗留 | **F-101** 同路径两条 point_id；**F-102** `20261212T130405-daily` 0 字节空目录（recreate 打断） |
| 恢复演练 | 本轮未重跑；沿用 Stage 6.6 的 `restore_s 477.8`（db_copy 466.2） |

### 27.6 资源

宿主 C: 可用 **445G / 953G（54% used）**；运行容器仅 `fundana-api` + `fundana-scheduler`；`docker ps -a` 他项目 4 个 Exited 容器未动；镜像 20 个；卷 64（未 prune）；`backups` 87G。

### 27.7 判定

| 项 | 判定 |
| --- | --- |
| Production | **DEPLOYED**（1.0.27 / 0066 / 85 表） |
| 发布 | gen101，首个 qualified 冻结证据 |
| 受控写（action-gap） | 通过（15 条入队） |
| 自然窗口 | **0/3**（12-12 周六不计；最早 12-14 计首日） |
| 回滚可用性 | 1.0.26 在场；本轮未演练回滚（无实际需求） |

## 29. Stage 6.16 验收记录（2026-12-13）

| 项 | 记录 |
| --- | --- |
| 维护窗口 | 12-12 23:44 停 scheduler → 23:48 起 pre-1.0.28 状态包 → 00:41 健康双口径验证 → 01:0x 回填完成；窗口约 90 分钟 |
| 状态包 | backups/20261212T234803-pre-1.0.28：valid、PROTECTED、point_id 300aeb0bc8ead6ec866620b240afd19b、9,467,729,628B、elapsed 1677.1s、schema 0066、generation 102、publication 414f6da3…、nav 2026-12-11、funds 9,219、nav_rows 10,468,775、quick_check ok、reports_vs_db true |
| 迁移 | 0067 应用（89 表）。**第一次 migrate --apply 打印 {"scanned":0,"recorded":0} 但未落库**，重跑才 applied；已回读 schema_migration + pragma table_info 验证 |
| 镜像 | fundana:1.0.28 sha256:6a7888ff0788…（GIT_SHA ceb476c）；三次构建，前两次弃用原因见 audit_report §25.1 |
| 容器 | fundana-api + fundana-scheduler 均 1.0.28 healthy；healthz tables 87（bootstrap 口径）、code_version 1.0.28 |
| F-99 生产生效 | coverage-project 回填：written 2（gen101 94.8524 / gen102 95.7559，id_scheme chained_double_hash），context_evidence_missing 136 |
| F-100 生产生效 | checks.nav 双口径：published 95.76%（8,718）/ current 95.49%（8,742），delta 0.27，drift +24（estab_future_unverified） |
| F-83 生产生效 | D-105 B：24 只未核验未来成立日重新计入义务分母；92 只 estab 缺失仍计入并告警 |
| 发布基线 | gen102 414f6da3…，nav 2026-12-11，coverage qualified，supersedes gen101（revision_reason nav_revision） |
| 22:50 窗口 | 20261212T225000-daily-00111d 22:50:00 → 22:58:33 success；**周六轮次，不计自然交易日** |
| 自然窗口 | **0/3**（12-14 起算） |
| 备份 dry-run | 13 目录：cleaned 0 / marked 5 / skipped 8；13:04 目录已 4.65GB，需标 INTERRUPTED（未落标记，/backup 为只读挂载） |
| UI | ui_screenshots_stage616.zip 1,546,274B / 20 entries / testzip ok；浏览器下载未落盘（服务端 CSV 37 行已取） |
| 回归 | 宿主 1,770 OK / skip 12 / 184.2s；镜像 1,770 OK / skip 12 / 208.4s |
| 回滚可用性 | fundana:1.0.27 / 1.0.26 在场；0067 为加表加列，1.0.27 可读（未演练回滚，无实际需求） |
| 资源 | 宿主可用 426GB/953GB；backups 105GB；本轮未 prune |

## 30. Stage 6.17 生产验收记录（2026-12-13 16:34 → 18:35 +08:00，生产 1.0.28 → 1.0.29）

| 项 | 记录 |
| --- | --- |
| 维护窗口 | 16:34 stop scheduler → 17:46 两容器 healthy，实际 72 分钟（窗口上限 180 分钟） |
| 状态包 | `backups/20261213T163430-pre-1.0.29`：total 9,492,194,846B、db 9,033,629,696B、elapsed 1,546.9s、quick_check ok、reports_vs_db true、publication_during_backup false、PROTECTED、恢复点 `f2bae5d7d68b14cd3ca3ec5b53b87db2`、schema 0067、gen 102、pub `414f6da3…`、funds 9,219、nav_rows 10,468,775 |
| 迁移 | `0068_holdings_scope_ledger` 17:02:06 / `0069_forward_time_semantics` 17:02:07 / `0070_metric_event_evidence` 17:02:08；表 91；dry-run risk high（0069 含 UPDATE），恢复点满足后放行 |
| 镜像 | `fundana:1.0.29` = `sha256:fa52fe24f9761d189abc893572bcb018d0ca2f4e324499efe57c26622a868941`，GIT_SHA `4e277cd`；1.0.29 共四次构建，前三次因 F-94 假分红残留 / F-115 / F-116 弃用 |
| 容器 | fundana-api + fundana-scheduler 均 1.0.29 healthy；healthz `{"ok":true,"tables":89,"code_version":"1.0.29"}`（DB 实际 91 表，口径不同） |
| F-111 生效 | `status_effective=warn`、run `ok/raw skipped`、stall `consecutive 1`、publish `blocking 0 / warning 4`（codes dsr_skill/stale_publication/validation_cross_source/valuation_unavailable）、nav `ok 95.76% lag 0` |
| F-94 生效 | `repair-metrics --as-of 2026-12-11`：archived 76,032 / recomputed 8,448 / failed 0；逐行比对 75,132 行仅 6 行 >0.01pp，全为 009605（365d 6.40→2.87） |
| F-115 生效 | `/api/v1/meta/datasets`：pool `frozen / 2026-12-11`，11 数据集 4 冻结 / 7 当前，最大滞后 1 天 |
| F-116 生效 | `/api/v1/publications/current`：nav/metric/coverage 均 2026-12-11、coverage_pct 95.7559；UI hero 显示指标日 2026-12-11，`未提供` 0 次 |
| 发布基线 | 仍为 gen102 `414f6da355584fa7be935d61eb20e5ff`（12-12 22:58:33），本轮未产生新 generation —— 12-13 无新有效净值日 |
| 自然窗口 | 12-13 只有 `20261213T073000-daily-c3709f` skipped（`no_new_effective_date`）；连续交易日 **0/3**，12-14/15/16 尚未发生 |
| UI | 14 张 PNG，ZIP `ui_screenshots_stage617.zip` 1,554,267B / 19 entries / testzip ok；J7 浏览器下载未落盘（服务端 CSV 37 行 49 字段） |
| 回归 | 宿主 1,826 OK / skip 12 / 197.2s；镜像 1,826 OK / skip 12 / 204.9s |
| 回滚可用性 | fundana:1.0.28（`6a7888ff…`）在场；0068–0070 只加列加表，未演练回滚 |
| 资源 | 宿主可用 394GB/953GB（41% 余量）；backups 123GB；镜像 34 / 卷 66 / Build Cache 33.99GB；本轮未 prune |
| Git | 本地 HEAD `4e277cd`，push BLOCKED（github.com→198.19.221.96，TLS SEC_E_INVALID_TOKEN；ssh.github.com→198.19.246.39 close）；tag v1.0.29 未创建 |

