# 审计变更记录（audit_changelog.md）

- 对比对象：第一轮（`free_fund_api_audit_2026-12-08.md`、`api_test_report.md`、`integration_audit.md`、`api_test_results.json`）→ 第二轮（`api_test_report_v2.md`、`api_test_results_v2.json`、`integration_audit_v2.md`、`audit_findings.md`、`implementation_plan.md`）
- 原始证据全部保留：`evidence/`、`pcap.jsonl`、`probe.py`、`analyze.py` 未覆盖、未删除
- 本轮新增证据：`evidence2/EM-03r2/`（盘中多时点，23 轮）、`evidence2/EIDr2/`（12-08 窗口重测，50 次请求含 20 次重跑）、`evidence/EM-02b/`（分页/日期 16 次）、`drafts/db_probe*.py`（DB 复核）
  - 更正（第三阶段复核）：本行原文写作 `evidence/EM-03r2`、`evidence/EIDr2`，这两个目录不存在，实际落在 `evidence2/`；`integration_audit_v2.md` L74/L193 的同一处路径也按此更正。

## 1. 结论变更总览

| # | 第一轮结论 | 第二轮结论 | 类型 | 关键依据 |
|---|---|---|---|---|
| 1 | EID-01 **STALE**（慢一个交易日） | **有 12-07 数据，与 em_b1 逐位一致** | **推翻** | 重测窗口放到 12-08；000003 0.908/1.118、000005 1.0279/1.5678、000015 1.2137/1.6043、000074 1.894、000084 1.2624/1.5004、000606 1.0811/1.3856 |
| 2 | 22 个接口 | **23 个测试单元 / 22 个逻辑接口** | 修正 | pcap 有 23 个 endpoint_id（含 EM-03b） |
| 3 | EM-03 对主动基金"仅 2/114 有估值" | **方法不成立，结论方向成立** | 修正 | 名称启发式不可靠；按 `type_text` 复核：主动债基 **0/218**；指数类 30 只 9 轮采样 GSZ 全程不变 |
| 4 | EM-03 值得作为 P1 接入 | **不接** | 推翻 | GSZ 静态不变、主动债基零覆盖、对筛选零价值 |
| 5 | 新建 `source_health` 表 | **否决** | 推翻 | `source_state` 已按 `(source_id,key)` 细化，100,790 行 |
| 6 | GSZ=null / GZTIME 非当日 → 记源失败 | **否决（假熔断）** | 推翻 | 218 只主动债基本就不支持，每轮都会误伤 |
| 7 | 回滚 = 关闭 `require_cross_check` | **否决** | 推翻 | 削弱门禁；改用独立 feature flag |
| 8 | `fund_estimate` 无 `estimated` 字段却写 `estimated=1` | **确认契约矛盾** | 确认+修正 | 改用 `provider/method` 消解 |
| 9 | 容差 0.001/1% 可继续用 | **必须改** | 推翻 | 7,502 行只靠相对容差通过；NAV≥5 档 1%=1.2 元 |
| 10 | 自建估值 P2 可做 | **暂缓** | 降级 | 无久期/评级/票息/个券价格；指数仅 4 条 |
| 11 | 未提及发布链路 | **P0：已停摆 4 天** | 新增 | generation 93 停在 12-04；12-08 guard `as_of_mismatch` |
| 12 | 未提及跨源校验日期错位 | **P0-03** | 新增 | 4 只样本 a=NAV(d+1)、b=NAV(d) |
| 13 | 未提及覆盖率分母 | **P0-02** | 新增 | 514 只新基金把 12-07 覆盖从 90.95% 压到 88.68% |
| 14 | 未提及 `fund_metric` PIT | **P1-01** | 新增 | 12-04 仅剩 4,419 行 → 6,752 只 metric_lookahead |
| 15 | 未提及健康检查语义 | **P1-03** | 新增 | FailingStreak=170 但进程正常 |
| 16 | 未提及 `nav_gap_queue` 0 行 | **P2-04（待验证）** | 新增 | 表空，代码齐全 |
| 17 | 未标注 TX-03/SN-01 替代路径 | **文档缺陷** | 修正 | pcap 的 URL 与文档示例不同 |

## 2. 接口清单变更

| 接口 | 第一轮 | 第二轮 | 变更理由 |
|---|---|---|---|
| EM-01 `pingzhongdata` | 主源 | **主源（不变）** | 572KB/只、字段最全、已在用 |
| EM-02b `lsjz` | 校验源，建议提升回补优先级 | **保持校验，回补需改造** | pageSize 硬上限 20（50/100/200 都只回 20）；货基 DWJZ 语义冲突 |
| EM-03 | P1 接入盘中估值 | **不接** | GSZ 静态、主动债基 0/218、对筛选零价值 |
| EM-03b | 备用域名（未单列） | **同一接口的备用域名** | 同 payload，不算独立源 |
| EID-01 | STALE，不接 | **新增：官方裁判源（按需）** | 推翻 STALE；逐位一致；6s/req 限速只影响人工核验 |
| TX-01 / TX-02 | 可用 | **不新增** | 与 EM 同值，无增量 |
| TX-03 | 短窗回补 | **可选（条件）** | 无 `growth_pct`、需自算收益（分红/周频有风险）。**"只回最近 2000 根"已证伪**：见 §6.3，`year_all` 返回全历史 |
| DJ-03 | 第二校验源 | **保持（不变）** | size=1000 单页；403 时降级 em_lsjz |
| DJ-09 | 派生指标 | **不接** | 口径不可控，禁止进榜单 |
| SN-01 | 场内行情 | **条件接** | 只有做 ETF 折溢价才需要，且必须与同日正式净值配对 |
| SN-02 | 可用 | **不接** | 对债基筛选无价值 |
| THS-01 | PARTIAL | **不接** | `date` 语义不明，无增量 |
| TX-04 / DJ-02/04/05/06/07/08 | 可用 | **不接** | 与现有源重复 |
| TX-05 | BLOCKED（interface offline） | **移除** | 24 次恒 47B，业务下线 |
| EM-02 | EMPTY | **移除** | 空壳 |

**净变化**：新增 1 个（EID-01，按需）、降级 2 个（EM-03、EM-02b）、移除 2 个（TX-05、EM-02）、条件接 2 个（TX-03、SN-01）。

## 3. 统计口径变更

| 指标 | 第一轮 | 第二轮 | 说明 |
|---|---|---|---|
| 接口数 | 22 | **23 测试单元 / 22 逻辑接口** | 21 任务书 + EM-02b + EM-03b |
| 独立上游 | 未明确 | **6 家**（腾讯/蛋卷/东财/证监会/同花顺/新浪） | 同源不同端点不重复计 |
| PASS/PARTIAL/LIMITED/BLOCKED/EMPTY | 15/4/—/1/1（22 逻辑） | **17/3/1/1/1（23 单元）**；22 逻辑口径为 16/3/1/1/1 | EID 由 STALE→PASS（+1 PASS）；EM-03 由 PARTIAL→**LIMITED**（新增状态：接口可用但对本业务无信号）；TX-05/EM-02 仍计 BLOCKED/EMPTY 并标"移除" |
| 请求次数 | 124 | **92**（EID 30、EM-03 46、EM-02b 16） | 原文写"本轮 87（EM-03 41）"是错的，见 §6.2 的重算 |
| 免费/匿名/许可 | 混为一谈 | **三分**：免费访问 ✅、匿名访问 ✅、商用许可 **UNKNOWN** | 第一轮把"无需 key"等同"可无限使用" |

## 4. 被推翻结论的详细理由

### 4.1 EID STALE（最重要的一次自我纠错）

**错在哪**：`probe.py` 的 `eid_url(code,start,length)` 把 `endDate` 写死为 `2026-12-04`（`probe.py:235-245`），`variants()` 的 `wide_window` 也止于 12-04。查询窗口被人为截断，却据此判断"官方最新只到 12-04"。

**怎么发现的**：本轮按任务要求"扩大日期范围至实际审计当日"重测，窗口 `2026-11-20..2026-12-08`，10 只基金 × 3 请求，全部返回 12-07 数据。

**教训**：任何"数据滞后"结论必须先证明"查询窗口覆盖了目标日期"。这条应写进审计规范：**判 STALE 前，先打印实际请求 URL 与窗口**。

### 4.2 EM-03 覆盖率（方法错、方向对）

**错在哪**：用基金名称是否含"指数/ETF/联接/LOF"分类，得出"主动型 114 只中 2 只有 GSZ"。名称不能代表投资类型（很多主动债基名字里带"增强""指数"）。

**怎么改的**：用项目自己的 `fund.type_text` 分类，按 218 只主动债基抽样，**0 只有非空 GSZ**；对 248 只基金做 23 轮采样（45 分钟、5,704 条，其中 30 只有 GSZ），**GSZ 一次都没变过，只有 GZTIME 推进**，`|GSZ-NAV|` 的 p90 仅 0.0003——即"昨日净值 + 万分之几偏移"，不是实时估值。

**教训**：分类必须用结构化字段，不能用字符串匹配。

### 4.3 EM-03 值得接入（结论反转）

第一轮认为"有 82% 指数类覆盖，值得接"。本轮实测：GSZ 不随盘中变化（只有 GZTIME 推进），且项目宇宙全是债基（`type_group='bond'` 9,215 只），主动债基零覆盖 → **接入收益为 0，维护成本为正**。

### 4.4 新建 `source_health` 表（重复建设）

`source_state` 已有 `source_id, key, last_attempt_at, last_success_at, last_status, consecutive_failures, cooldown_until, last_raw_sha256, last_error`，且 key 已细化到单基金（`em_jbgk` 10,145 行、`em_pzd` 8,800 行）。第一轮方案里 90% 字段重复。

### 4.5 容差可继续用（数据反驳）

7,502 行只靠 1% 相对容差通过，其中 7,501 行是同源对；4 只抽样显示实际是跨日比较。NAV≥5 档（场内 ETF）1% = 1.2 元，max delta 1.2350 被放过。

## 5. 新增结论的详细理由

### 5.1 发布链路已停摆（第一轮最大遗漏）

第一轮只审"接口与接入"，没看"系统是否还在正常产出"。本轮 `docker inspect` + `publication` 表发现：最近成功发布是 12-04 21:32（generation 93），12-05/06/07 全 skipped、12-08 failed。根因是同轮双 freshness（`daily.py:171` vs `engine.py:1156`）+ fuse 中途扩容。

### 5.2 跨源校验日期错位（第一轮最大盲区）

`cross.py:143-153` 的 date_lag 救援只比对 `latest[code]`，不比对 `sd+1`。上游"值前进、日期滞后"的中间态被 1% 容差记成 pass。这直接导致"pass 97%"这个数字不能作为数据质量证据。

### 5.3 覆盖率分母含新基金

`freshness.py:111` 用 `fund` 全表活跃数作分母。12-08 fuse 新增 514 只（`first_seen_date='2026-12-08'`），12-07 覆盖从 90.95% 掉到 88.68%，有效净值日从 12-07 退回 12-04。

## 6. 方案修正

| 第一轮方案 | 第二轮方案 | 修正理由 |
|---|---|---|
| 新建 `source_health` | 复用 `source_state` + 能力级聚合 | 避免两套真相 |
| GSZ=null 记失败 | 行级 `not_supported`，不计源失败 | 218 只主动债基本就不支持 |
| 回滚关 `require_cross_check` | 独立 `features.*` 开关 | 不削弱门禁 |
| `fund_estimate` 加 `estimated` 位 | 用 `provider/method` | 布尔位与来源会打架 |
| 估值 P1 接入 | 不接 | 零收益 |
| 容差保持 | AND + 分档 + 三态 | 数据验证 |
| 自建估值 P2 | 暂缓，改事后归因 | 数据基础不足 |
| 未提发布 | A 批 6 个任务优先 | 系统已停摆 |

## 7. 仍未解决（不假装已解决）

| 事项 | 状态 | 为什么没解决 |
|---|---|---|
| `nav_gap_queue` 为何 0 行 | 待验证 | 需读调用点 + 手工触发，本轮时间用于 P0 |
| EM-03 生产级限流 | 未测 | 45 分钟 × 2 分钟只能证明低频可用 |
| EID 对 ETF/LOF/清盘基金覆盖 | 部分验证 | 4 只恒 0 行，原因未定 |
| 12-05/06/07 21:30 为何也 skipped | 部分验证 | 已见 controlled_skip（nav_date=12-07、as_of=12-04、reason=no_new_effective_date），但是否还有第二原因未定 |
| 六家上游许可 | UNKNOWN | 无公开条款，需人工/法务 |
| 自建估值可行性 | 结论"暂缓" | 缺久期/评级/票息/个券价格，非本轮可补 |

## 8. 方法学改进（本轮新增的审计纪律）

1. **判 STALE 前先打印实际请求 URL 与日期窗口**——第一轮 EID 错误的直接原因。
2. **分类必须用结构化字段**，不用名称/字符串匹配——EM-03 覆盖率错误的直接原因。
3. **"HTTP 200" 不等于"数据有效"**——必须校验字段非空、时间戳推进、数值关系自洽。
4. **同源端点不算跨源**——必须按 vendor 打标，否则一致率虚高。
5. **审计必须包含"系统是否还在跑"**——不只看接口，要看 `publication`/`run_stage`/`docker inspect`。
6. **任何"通过率"都要先问分母和比较对象是否同质**——跨日比较 + 同源对 = 双重虚高。

---

**结论**：第一轮审计在"接口可用性"层面基本正确（15 个 PASS 经复核仍成立），但在"结论可靠性"和"系统现状"两个层面存在系统性缺陷：1 个 STALE 误判、1 个分类方法错误、3 个方案性错误（source_health / 假熔断 / 关闸回滚）、2 个重大遗漏（发布停摆 / 校验错位）。第二轮已全部修正并给出可执行任务书。

---

## 9. 第三阶段（2026-12-08）：核心故障修复 — 结论变更与更正

### 9.1 对上一阶段结论的更正

| 上一阶段的说法 | 第三阶段核实 |
| --- | --- |
| 「12-05/06/07 21:30 已见 controlled_skip（nav_date=12-07、as_of=12-04、reason=no_new_effective_date）」 | **是推断，不是库里的证据**。旧代码的 skip 分支只写 `notes="types=bond force=False"`，不落 `as_of`/`coverage`；现在能确定的是「当轮有效净值日没有前进、覆盖率判定未达 90%」，具体分子分母无法复原。第三阶段起 `controlled_skip` 落 `run_stage.detail`（nav_date/as_of/prev_max/prev_effective/coverage_pct/by_reason），下次可查 |
| 「本轮请求 87（EM-03 41）」 | **92**（EID 30、EM-03 46、EM-02b 16）；87 是重复计数。恒等式 92 = pcap 去重 76 + 未入 pcap 16 |
| 「TX-03 只回最近 2000 根」 | **证伪**：`year_all` 返回全历史（000001 6,045 行到 2001-12-21）；2000 来自被截断的 64 KB pcap body |
| 「EM-03 缺失 39 只原因未定」 | **已定**：35 只已清盘 + 4 只后端收费份额（000108/000140/000160/000582），单码请求恒 123 B 空载荷 |
| §6.2「新规则通过 185,948 > 旧规则 184,835」 | **口径混用**：184,835 是同日集按库内 status 计数，185,948 是全行按 delta 套规则。同口径下旧 184,835 > 新 179,739；`R1⊂R0` 实测成立（R1_pass_not_R0 = 0） |

### 9.2 新增故障（原审计未发现，本阶段修复）

| 编号 | 故障 | 证据 | 修复 |
| --- | --- | --- | --- |
| T18 | 阈值毒化批次：空母体估出全 NULL 阈值仍固化进 `screen_threshold` | 批次 `daily-2026-12-07-v11` 7 行 global 全 NULL、n=0；同日重跑 formal 17（正常 156/160） | `usable_thresholds` + `load_frozen` 判空 + `freeze_skipped=empty_mother` |
| T19 | 门禁按任务日查 run_context 查不到就静默重算 | `run_context` 主键是 nav_date，gate 手里是 screen 的 run_id 与任务日 | 迁移 0045 `screen_run_id` + `load_by_run` + `daily.link_screen_run` |
| D-01 | raw 对象被清理后缓存永久失败 | `csrc_lifecycle_pdf/1617188` 的 sha 在 `raw_object` 与 raw 目录都不存在，源 `ttl_days=3650` | `fetch/http._cached_body` + `lifecycle_csrc` 捕获 KeyError 回落网络 |

### 9.3 交付物

`core_repair_plan.md`、`core_repair_report.md`、`regression_test_report.md`、`tolerance_validation.json`（+ `tolerance_shadow.py`/`tolerance_shadow_post.py`/`make_tolerance_validation.py`）、`production_readiness.md`；`implementation_plan.md` 增第三阶段回执（28,538 B）。

### 9.4 上线与 T20（2026-12-08 13:20–13:35）

用户 13:18 确认 5 条待确认后部署：备份两个卷（var 2,088,448,214 B / reports 36,742,653 B）→ 构建 `fundana:1.0.1` → 停 scheduler → `up -d api`（生产库迁移到 `0045_run_context_screen_link.sql`）→ 一次性容器跑首轮 `daily --types bond --force --quiet`：`RC=0`、24/24 阶段 ok、`generation 94`、`publication_id=48069f312c1548bea388553e2815cfc2`、`nav_as_of=metric_as_of=2026-12-07`、`lookahead_rows=0`、`formal 160`、`publish_verify problems=[]`；随后 `up -d scheduler`。

**新故障 T20（上线后 30 分钟内发现）**：`/api/v1/health/daily` 的 `nav` 项仍走 `freshness.nav_coverage`（fund 全表分母），报「有效净值日 2026-12-04 落后 3 天」，与同一时刻已发布的 12-07 矛盾——P0-02 的第四个出口。改为 `runcontext.latest(conn)` 优先、fund 表重算值单列 `recomputed`；`tests/test_ops_health.py` +2 项（`NavBlockSourceTest`）。修复后 `nav.status=ok`、`lag_days=0`，整体 `/api/v1/health/daily` = `ok`。全量回归 **902 项 OK（skipped=11）**。

**新故障 T21（同小时内）**：调度器 `last_exit` 是进程内存变量，12-08 07:30 那次失败的 1 被它一直写回心跳，手工补跑成功后 `fundana-scheduler` 仍 `unhealthy`、`/health/daily` 的 scheduler 项报 warn。加 `latest_daily_success_epoch()` + `effective_last_exit()`（成功轮晚于最后一次调度运行就清 0），`tests/test_docker_scheduler.py` +5 项。修复后 healthcheck `healthy`、心跳 `last_exit=0`、整体 `status=ok`。全量回归 **907 项 OK**。

### 9.5 验证基线

全量回归 840 → **900 项 OK（skipped=11）**；隔离回放 replay9 **21/21 阶段 ok**、generation 94、`publication_id=baa3f719…`、`lookahead_rows=0`、`nav_as_of = metric_as_of = 2026-12-07`。生产库未写入（仍是 schema 0043、generation 93）。

> **校正（2026-12-08 14:20）**：本句所述状态已被 13:24 的部署推翻 —— 生产库现为 schema **0045**、generation **94**。最终状态见 §10。

## 10. 第四阶段：生产稳定性验收（2026-12-08 13:53 – 14:20）

**性质**：只读生产取证 + 隔离库/隔离卷演练；未改业务代码、未写生产库、未重启生产容器。

**版本取证**：`fundana:1.0.1` = image `7e72ad867f87`，两容器同镜像、Restarts=0；容器内 115 个 `fundana/**/*.py` 与工作树逐文件 sha256 **完全一致**（`tr -d '\r'` 后 diff 0 行）；镜像无 labels、无 .git，`code_version=0.1.0`、`config_hash=abad5e67…`。

**生产状态**：schema 0045、`quick_check=ok`、库 7,148.5 MB、WAL 0 字节；publication gen 94（nav_as_of 12-07）与指针、`publication_attempt`（6 行全 committed）、`screen_run` 一致；`run_context` 仅 1 行（12-07）、`universe_scope` 仅 1 个 business_date。

**真实调度记录**：12-05/06 及 12-07 早间 skipped（snapshot 仍 12-04，直接证据）；12-07 21:30 skipped（snapshot 12-07、覆盖率 87.2% < 90%，推断但被 health 的 `recomputed=12-04` 印证）；12-08 07:30 **failed**（`as_of_mismatch: screen_run nav_as_of=12-04 != as_of=12-07`）；12-08 13:24 `--force` success（24/24、gen 94）。**自动调度未通过验收**：成功那轮靠人工 `--force`。

**新增专项结论（每项均有隔离探针）**

| 专项 | 结论 | 产物 |
|---|---|---|
| run_context 不可变 | **不成立**：S1/S2/S3/S6/S7 实测覆盖、screen_run_id 丢失、并发混搭、无 status | `immutability_probe.out` |
| 覆盖率 | 池口径 92.64%，全活跃 **88.52%**；236 只新基金将永久排除 | `coverage_q.out` |
| 缺口队列 | 机制有效但只抓「整交易日塌陷」；491 对单只缺口从未入队；生产 0 行 | `gap_queue_probe.out` |
| 空榜门禁 | S4/S5 两处非正式榜掩盖正式榜归零；S8 由 gate 兜底 | `guard_matrix_probe.out` |
| 跨源校验 | 门禁看 12-07 的 **24 行**，当日 12-08 的 **17,062 行**未进门禁；soft 吞 date_shift（应 37.56% → block） | `cross_notes.md` |
| 阈值固化 | `usable_thresholds` 被 3 个恒非 None 元数据架空（退化为 n>0）；k=5 吞缺失维；fund_metric 无 PIT | `threshold_notes.md` |
| 备份/回滚 | 恢复 71s 可用、migrate 0.4s；备份**同卷**且停在 gen 93/0043；raw 5,729 sha 永久丢失；R3 无官方回滚、`verify` 有盲区 | `rollback_notes.md` |

**文档校正**：本文 §9.5 与 §9.4 末尾关于「生产库未写入（仍是 schema 0043、generation 93）」的表述已被本阶段推翻，最终状态见下表；其余文档（`core_repair_plan.md`、`core_repair_report.md`、`production_readiness.md`、`regression_test_report.md`、`implementation_plan.md`）已各追加「附录 A：阶段状态校正」，正文保留历史原貌。

| 项 | 历史表述 | 最终状态（2026-12-08 14:20） |
|---|---|---|
| 生产 schema | 0043 | **0045** |
| 生产 generation | 93 | **94**（`48069f312c1548bea388553e2815cfc2`，nav 12-07） |
| 部署 | 未部署 | **已部署 1.0.1**（7e72ad867f87），两容器 healthy |
| 首轮阶段数 | 21/21 | **24/24**（21/21 是隔离回放 replay9 的口径） |
| 测试 | 907 项 OK | **896 通过 / 11 跳过 / 共 907** |
| 第二轮请求 | 92 | 96 次去重后 92 次业务请求；第一轮 124 次含 14 行重复 |

**本阶段交付**：`production_stability_report.md`、`run_context_integrity_report.md`、`data_quality_validation.md`、`rollback_validation_report.md`、`remaining_findings.md`、`next_phase_plan.md`；探针脚本与原始输出在 `stage4/`。

**九问速答**：①生产已恢复但仅「人工可发」，自动调度未验收；②**否**（21:30 与次日 07:30 均 PENDING）；③扩容**不会**重现停摆（as_of 漂移已修），但 236 只新基金会造成永久排除与覆盖率虚高；④**会**破坏历史快照（F-03）；⑤异常空榜仍能绕过 guard 单层（F-12），但被 gate 的 `no_formal_members`/`stale_publication` 兜住；⑥跨源校验**不真实独立且统计不可信**（F-01/F-02/F-19）；⑦备份恢复**已隔离验证**，R3 回滚**未通过**（无官方能力、`verify` 盲区）；⑧**无 P0**，存在 10 项 P1（F-01…F-11）；⑨**不具备**开始多数据源接入的条件，需先关闭 A 批。


