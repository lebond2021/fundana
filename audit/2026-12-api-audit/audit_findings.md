# 第二轮反向审计：问题清单（audit_findings.md）

- 审计日期：2026-12-08
- 审计对象：`C:/Users/nick/Documents/fund/fund`，运行态容器 `fundana-api` / `fundana-scheduler`
- 证据来源：源码逐行阅读、`/app/var/db/fundana.db`（7.39GB）SQL 复核、`docker logs`、`runs/` 产物、`audit/2026-12-api-audit/evidence/` 原始响应
- 只读声明：本轮**未修改**任何业务代码、生产库、部署配置或调度任务；所有 SQL 均为 SELECT
- 严重度定义：**P0** 实施前必须解决的阻断问题｜**P1** 显著影响数据正确性或可运维性｜**P2** 会造成误导或维护负担｜**P3** 待验证/低风险

## 0. 统计

| 严重度 | 数量 | 其中"上一轮已提但判错" | 其中"本轮新增" |
|---|---|---|---|
| P0 | 3 | 0 | 3 |
| P1 | 6 | 1（部分） | 5 |
| P2 | 6 | 2 | 4 |
| P3 | 3 | 1 | 2 |
| 合计 | 18 | 4 | 14 |

**最重要的一句话**：第一轮审计把注意力放在"接哪个新 API"，漏掉了"现有链路已经停了 4 天"。P0-01/P0-02/P0-03 全部属于现有系统，与新增数据源无关。

---

## P0（阻断）

### P0-01 同一次 daily 内两处 freshness 计算，as_of 自相矛盾 → 发布必失败

| 项 | 内容 |
|---|---|
| 证据 | `fund/fundana/daily.py:171` `as_of = freshness.effective_nav_date(...) or nav_date`；`fund/fundana/screen/engine.py:1156-1158` `fresh = freshness.assess(...); as_of = fresh.get("as_of")`；`fund/fundana/publish/guard.py:86-92` 比对二者 |
| 实测 | run `20261208T073001-daily-ab8b5c`：07:30:07 算出 as_of=**2026-12-07**；07:32:24 screen 算出 nav_as_of=**2026-12-04**；guard 返回 `as_of_mismatch: screen_run nav_as_of=2026-12-04 != as_of=2026-12-07`；`run_stage` seq14 publish_precheck = failed |
| 影响 | 2026-12-04 之后**零次成功发布**；最近 publication generation 仍是 93（`20261204T213226-screen-238bb0`）；scheduler 容器 `unhealthy`、FailingStreak=170 |
| 触发条件 | 只要 fuse 在两处计算之间把 universe 改大，就必然触发（每天 07:30 都会跑 fuse） |
| 修复建议 | **单一事实来源**：daily 计算一次 `freshness.assess()` 的结果（含 as_of/universe/coverage），作为参数传给 `run_screen`，禁止 screen 内部重算；或让 screen 返回自己算的 as_of 并由 daily 采用。二者选一，不能各算各的 |
| 验收标准 | ① 同一次 daily 的 `screen_run.nav_as_of == daily 记录的 as_of`，写进 run_stage 明细；② 连续 3 个交易日 07:30 与 21:30 两轮均 committed；③ 新增测试：mock fuse 在两处之间扩容，断言 guard 不再出现 as_of_mismatch |

### P0-02 覆盖率分母包含"刚发现、尚无净值历史"的基金 → 有效净值日结构性倒退

| 项 | 内容 |
|---|---|
| 证据 | `fund/fundana/fuse/identity.py:87` 批量 `INSERT INTO fund`；`fund/fundana/freshness.py:111` `effective = next((r for r in by_date if r[1]/universe >= min_coverage), None)`，分母是 `fund` 全表活跃基金数 |
| 实测 | 12-08 07:32:08 fuse 新增 **514 只**（`first_seen_date='2026-12-08'`，278 只有任意净值、269 只有 12-07 净值）。排除后 universe 8,240、12-07 覆盖 7,494 = **90.95%** → 有效日 12-07；纳入后 universe 8,754、12-07 覆盖 7,763 = **88.68%** → 有效日退回 12-04 |
| 影响 | 每次名录扩容都把有效净值日往回拉一天甚至数天；新基金永远拉低覆盖率，且越晚进入的基金越拖累 |
| 触发条件 | 任意一次 fuse 新增基金（尤其季报期、新发基金密集期） |
| 修复建议 | 分母改为"**在评估日已存在且应有净值**"的基金：`first_seen_date <= 评估日 - N`（N 取 5 个交易日）且 `status='active'`，并把该口径写进 `freshness.assess` 的返回（`universe_used`、`excluded_new`），API 与报告同步展示 |
| 验收标准 | ① 新增 514 只后 12-07 覆盖率仍 ≥90%（用 12-08 数据回放验证）；② `/api/v1/health/daily` 返回 `universe_used` 与 `excluded_new`；③ 单测：universe 中混入 first_seen=今日 的基金，断言 effective_date 不变 |

### P0-03 跨源校验的日期基准错位，被 1% 相对容差掩盖 → "97% 通过率"不可信

| 项 | 内容 |
|---|---|
| 证据 | `fund/fundana/validate/cross.py:86-190`；value_a 取快照自报 nav_date 的 `unit_nav`，value_b 用同一 nav_date 精确 JOIN `fund_nav_daily`（`cross.py:111-113`）；`cross.py:143-153` 的 date_lag 救援**只比对 `latest[code]`（库内最新净值日）**，不比对 `sd+1` |
| 实测 | `business_date=2026-12-04` 的 4 行：720003 value_a 1.8749（=12-03）vs value_b 1.8809（=12-02）；690002 1.3917 vs 1.3847；890011 1.1018 vs 1.1046；960029 1.2260 vs 1.2270。查 `fund_nav_daily` 确认 720003 12-03=1.8749、12-02=1.8809、12-04=1.8313、12-07=1.8127。12-08 行 a=b=1.8313（12-04 值）同样与 business_date 不符 |
| 影响 | ① `nav_cross_check` 的 `business_date` 是**运行日**不是净值日，pass 率不能作为数据质量证据；② 193,037 行 unit_nav 比较里 **7,502 行只靠 1% 相对容差通过，其中 7,501 行来自同一对 em_status_snapshot×em_nav_snapshot**；③ 高净值场内 ETF（NAV≈120）1% 容差 = 1.2 元，等于没有容差（max delta 1.2350 被放过） |
| 触发条件 | 上游"值已前进、日期列未更新"的中间态（每日盘中到晚间披露之间普遍存在） |
| 修复建议 | ① date_lag 救援增加 `sd+1`（及 soft-lag 窗口内任意日）比对，命中记 `date_lag` 而非 `pass`；② `business_date` 语义改为"被比较净值所属日"，运行日另存 `checked_at`（列已存在）；③ 容差改 AND 语义 + 按净值分档（见 §容差）；④ 同源对打标 `same_vendor`，不计入"跨源一致率" |
| 验收标准 | ① 重跑 12-04 批次，上述 4 行状态变为 `date_lag`；② 新增单测：构造 a=NAV(d+1)、b=NAV(d) 的快照，断言不得判 pass；③ 报表中"跨源一致率"只统计 `same_vendor=false` 的对；④ 分档容差上线后 mismatch 率与人工抽样一致（抽 30 行核对，误报 ≤1） |

---

## P1（显著）

### P1-01 `fund_metric` 单行覆盖，破坏 point-in-time

| 项 | 内容 |
|---|---|
| 证据 | 表主键维度 `(fcode, period_days, formula_contract)`，重算即覆盖 `end_date`；`screen/engine.py:238-249` 以 `stale_days = (as_of - end_date).days` 判 `metric_lookahead` |
| 实测 | 12-08 时点 end_date 分布：12-07 有 67,446 行、11-03 67,167、11-19 67,095、**12-04 仅 4,419**。screen run `20261208T073224-screen-75f289` 的 L1 8,675 只里 **6,752 只 reason_codes 首位 = metric_lookahead**，base_pass=0 |
| 影响 | 任何 as_of ≠ 最近计算日的筛选都拿不到指标；P0-01 一旦把 as_of 压回旧日，指标层立刻全灭（本次事故的直接放大机制） |
| 修复建议 | 短期：metrics 阶段按 `as_of` 计算并写入 `end_date=as_of`（而不是"今天"），保证同轮自洽；长期：改 `fund_metric` 为 `(fcode, period_days, formula_contract, end_date)` 多版本，保留最近 N 期 |
| 验收标准 | ① 同一 daily 内 `metric_as_of == screen_run.nav_as_of`；② `metric_lookahead` 计数 < 100（仅真实停牌/新基金）；③ 多版本迁移可回放：取 12-04 与 12-07 两期共存 |

### P1-02 空榜不硬失败

| 项 | 内容 |
|---|---|
| 证据 | `publish/guard.py:101-103` 仅当**所有榜单合计为 0** 时拦；`base_pass=0` 但榜单有历史遗留行时照常发布 |
| 实测 | run `20261208T073224-screen-75f289`：`base_pass_count=0`、`formal_count=0`，仍写出 nav_as_of=12-04 的报告 |
| 影响 | 用户看到"净值日 12-04、指标日 12-07"的报告而系统不报警；与 P0-01 叠加时，事故表现为"看起来正常" |
| 修复建议 | 增加 `base_pass_count == 0` 或 `formal_count == 0` → `empty_selection` 硬失败（可配置阈值），并在 `run_stage` 明细写原因码 |
| 验收标准 | 用 12-08 的 screen run 回放，guard 返回 `empty_selection`；正常日不误拦（连续 5 日验证） |

### P1-03 健康检查把"业务失败"当"进程不健康"

| 项 | 内容 |
|---|---|
| 证据 | `fund/deploy/docker/scheduler.py:214-220`：`last_exit != 0` → `--check` 退出码 1 → 容器 unhealthy |
| 实测 | `docker inspect fundana-scheduler`：Status=unhealthy、FailingStreak=170；实际进程存活、定时器正常、仅业务 exit=1 |
| 影响 | 每天 07:30 后必然 unhealthy，真正的进程故障被噪声淹没；监控告警失效 |
| 修复建议 | 健康检查只判"心跳新鲜度 + 进程存活"（心跳文件 mtime < 2×周期）；业务失败单独暴露为 `last_exit`/`last_error` 指标，由 `/api/v1/health/daily` 或告警通道处理 |
| 验收标准 | 模拟 exit=1，容器仍 healthy；杀掉进程，30s 内 unhealthy；`/api/v1/health/daily` 仍能报 `last_exit=1` |

### P1-04 `em_lsjz` 的 `pageSize` 静默截断 20

| 项 | 内容 |
|---|---|
| 证据 | 16 次实测（`evidence/EM-02b/`）：`pageSize=20/50/100/200` 全部只返回 20 行、4,474B，HTTP 200；`pageIndex=1` 12-07..11-10、`=2` 11-09..10-13 无重叠、`=100` 返 2018-10-17、`=200/300` 返 0 行（184B）；响应无 `TotalCount` |
| 影响 | 当前 `config/source_registry.yaml:93` 固定 `pageSize=20` 且仅作 `dj_nav` 403 降级，**暂无损害**；但任何"调大 pageSize 回补历史"的改动都会静默少取 90% |
| 修复建议 | registry 注释写明"pageSize 硬上限 20，不可调"；回补必须按 `startDate/endDate` 切片 + `pageIndex` 翻页 + 空页终止；解析层校验"返回行数 == 20 时继续翻页" |
| 验收标准 | 回补 1 年历史，行数与 `em_pzd` 同窗口差异 < 1%；无 `TotalCount` 时能正确终止 |

### P1-05 货币基金字段语义冲突（潜在污染）

| 项 | 内容 |
|---|---|
| 证据 | `em_lsjz` 对 000198 返回 `DWJZ=0.2189`（万份收益）、`LJJZ=0.7760`（七日年化）、`JZZZL=0.00`；`validate/cross.py:230 _parse_lsjz` 直接把 DWJZ 当单位净值 |
| 影响 | 当前宇宙 `type_group` 全为 `bond`，未触发；一旦扩池到货基，会把万份收益当净值写入/比较，产生数量级错误 |
| 修复建议 | 解析层按 `fund.type_text` 分流：货币型走 `gain_per`（万份收益）与 `seven_day_yield`，禁止写 `unit_nav`；`cross` 对货基跳过 `unit_nav` 比较 |
| 验收标准 | 单测：000198 解析结果 `unit_nav is None`、`gain_per=0.2189`；扩池回归中货基不产生 mismatch |

### P1-06 前端来源标签缺 `em_b1`/`em_b1_prev`

| 项 | 内容 |
|---|---|
| 证据 | `web/app.js:174-175` `NAV_SOURCE_LABELS` 仅 `em_pzd/dj_nav/em_lsjz`；后端 `fundana/data_health.py:105-107` 已有 `SOURCE_ALIASES={em_b1:em_nav_snapshot, em_b1_prev:em_nav_snapshot}` |
| 实测 | `fund_nav_daily` 落库 `nav_source` 分布：em_pzd 10,239,458 / **em_b1 180,593** / **em_b1_prev 14,809** |
| 影响 | 页面上直接显示内部枚举名，用户无法判断数据来源；前后端口径不一致 |
| 修复建议 | 前端补两个标签（"东财快照"/"东财快照(前值)"），并从 API 下发 label 而不是前端硬编码；加契约测试比对后端别名表 |
| 验收标准 | 页面任一基金详情显示中文来源；契约测试：后端别名表 ⊆ 前端标签表 |

---

## P2（误导/维护负担）

### P2-01 `publish/gate.py` 估值文案过期

`gate.py:533-535` 固定写 `valuation_unavailable`，理由为"fundgz 已下线、系统不提供实时估值"。EM-03 实际可用（虽对主动债基无效），文案与事实脱节。**修复**：改为"本系统不采集盘中估值（策略决定）"，并把该 warn 与"数据缺失"区分。**验收**：报告与 API 文案不含"fundgz 已下线"。

### P2-02 EID 解析四陷阱（不修就静默取空）

1. `aaData` 是 **dict 列表**不是数组列表（按 `r[4]` 取值必抛 `parse_fail`）；
2. 每个估值日**成对出现两行**（idStr 差 1，一行 `shareNetValue/totalNetValue` 全空），naive 取 `aaData[0]` 拿到空值；
3. 短名是 **GBK 字节**，utf-8 解出乱码，需 `gb18030`；
4. 货币基金 `shareNetValue` 为空、收益在 `gainPer`（000198=0.2135）。

**验收**：单测覆盖 000003（普通债基）/000198（货基）/成对行去重；解析结果与 `em_b1` 逐位一致。

### P2-03 EID 不含清盘/终止基金

实测 000087/000400/000798/165809 恒 0 行（`iTotalRecords=0`），疑为 ETF/LOF 或已终止不在公募披露范围。**影响**：EID 只能作"在存续基金"的裁判源，不能用于回补历史。**验收**：接入前先跑"基金是否在 EID 覆盖内"的探测并缓存结论。

### P2-04 `nav_gap_queue` 0 行，watchdog 是否真跑待验证

`ops_health.enqueue_gaps/take_gaps/mark_gap` 代码齐全，表结构完整，但库里**从未有记录**。可能是 ① 缺口确实为 0 ② watchdog 未被调度 ③ 入队条件过严。**待验证**（见 U-02）。**影响**：若 watchdog 没跑，净值缺口不会被自动回补，只能靠全量重拉。

### P2-05 六家上游许可全部 UNKNOWN

腾讯/雪球蛋卷/东财/证监会/同花顺/新浪均无公开 API 条款；匿名可访问 ≠ 允许商用/高频。当前项目为自用，风险可控；若对外提供服务需重新评估。**验收**：形成"源—许可—使用范围"登记表，随源上线更新。

### P2-06 第一轮报告口径不一致（22 vs 23）

报告摘要写 22 个接口，总表 23 行，`api_test_results.json` 的 `endpoints` 数组 22 个（EM-03b 未单列），`pcap.jsonl` 有 23 个 endpoint_id。**正确口径**：23 个测试单元 = 21 个任务书接口 + EM-02b + EM-03b 备用域名；其中 22 个逻辑接口；独立上游 6 家（腾讯/蛋卷/东财/证监会/同花顺/新浪；EM-03b 与 EM-03 同 payload，不算独立）。**验收**：v2 报告与 JSON 均按此口径，且给出换算表。

---

## P3（待验证/低风险）

- **P3-01 EM-03 限流与稳定性未测**：45 分钟 × 2 分钟一批的采样只能证明"低频可用"，不能证明生产级高频可用。若未来要接，必须先做 1 小时 × 30 秒的压力测试。
- **P3-02 THS-01 `date` 字段语义不明**：返回的日期是"净值日"还是"披露日"无法从响应判定，且该源对债基筛选无增量价值 → 不接。
- **P3-03 TX-03 缺少 `growth_pct`**：只有单位净值序列，日增长率需自算；遇到分红/拆分/周频数据会算错。仅可作短窗回补，且回补后必须走 `fund_nav_revision` 记录。

---

## 5. 上一轮报告的错误与遗漏（逐条）

| 编号 | 第一轮结论 | 本轮判定 | 依据 |
|---|---|---|---|
| E-01 | EID-01 判 **STALE**（官方比商业慢一个交易日） | **推翻** | 根因是 `probe.py:242` 写死 `endDate=2026-12-04`；重测窗口放到 12-08 后，000003/000005/000015/000074/000084/000606 均有 2026-12-07 数据，且与 em_b1 逐位一致 |
| E-02 | 22 个接口 | **修正为 23 测试单元 / 22 逻辑接口** | pcap 23 个 endpoint_id |
| E-03 | 用"名称含 指数/ETF/联接/LOF"判定类型，得主动型 2/114 有估值 | **方法不成立，结论方向仍成立** | 名称启发式不可靠；按 `fund.type_text` 复核，主动债基 **0/218** 有 GSZ |
| E-04 | 新建 `source_health` 表 | **否决** | `source_state` 已按 `(source_id,key)` 细化到单基金，100,790 行，字段覆盖 90% |
| E-05 | GSZ=null / GZTIME 非当日 → 记源失败 | **否决（会造成假熔断）** | 218 只主动债基本就不支持，每轮都会把健康源打成故障 |
| E-06 | 回滚方案 = 关闭 `require_cross_check` | **否决** | 削弱现有质量门禁；应改用独立 feature flag |
| E-07 | `fund_estimate` 表无 `estimated` 字段，但采集写 `estimated=1` | **契约矛盾确认** | 用 `provider/method` 替代布尔位 |
| E-08 | 未发现发布链路已停摆 4 天 | **重大遗漏** | generation 93 停在 12-04；12-05/06/07 全 skipped、12-08 failed |
| E-09 | 未发现跨源校验日期错位 | **重大遗漏** | 7,501 行同源对跨日比较被 1% 容差放过 |
| E-10 | 未标注 TX-03/SN-01 实测用了替代路径 | **文档缺陷** | pcap 中的 URL 与文档示例不同，报告正文未说明 |

## 6. 仍待验证（不得写成结论）

| 编号 | 事项 | 验证方式 | 阻塞什么 |
|---|---|---|---|
| U-01 | `nav_gap_queue` 为何 0 行 | 读 `ops_health` 调用点 + 手工触发一次 `enqueue_gaps` 看是否入队 | P2-04 的修复方向 |
| U-02 | EM-03 生产级限流 | 1 小时 × 30 秒 × 全池，统计 429/超时/丢弃 | 决定"是否接"（当前结论已是不接，故不阻塞） |
| U-03 | EID 对 ETF/LOF/清盘基金的覆盖边界 | 抽 50 只各类基金查 `iTotalRecords` | EID 作裁判源的适用范围 |
| U-04 | 12-04 之后每日 21:30 轮次为何也 skipped | 读 `daily.py` controlled_skip 分支 + 当日日志 | 判断是否还有第二个停摆原因 |
| U-05 | 六家上游许可 | 人工/法务确认 | 对外服务前的合规 |

## 7. 修复顺序（依赖关系）

```
P0-02（改分母）──┐
                 ├──> P0-01（统一 as_of）──> P1-01（metric 对齐 as_of）──> P1-02（空榜硬失败）
P0-03（日期基准）┘                                      │
                                                        └──> 容差分档（依赖 P0-03 先修，否则调的是失真分布）

独立可并行：P1-03（健康检查）、P1-04（pageSize 注释）、P1-05（货基分流）、P1-06（前端标签）、P2-01（文案）
```

**理由**：先修分母，覆盖率才不会抖；再统一 as_of，guard 才不会打架；指标层必须跟着 as_of 走，否则修完 P0-01 仍会 `metric_lookahead` 全灭；容差必须等日期基准修好后再调，否则是在错误的分布上选阈值。

---

**本文件为只读审计产物，不含任何代码改动。** 可执行任务见 `implementation_plan.md`。
