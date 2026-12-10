# 项目接入审计 v2（第二轮）

- 审计对象：`C:/Users/nick/Documents/fund/fund`（Windows 11 + Docker Desktop，容器 `fundana-api`/`fundana-scheduler`）
- 只读范围：源码、配置、数据库（`/app/var/db/fundana.db`，7.39GB）、运行日志；**未修改任何业务代码、生产库、部署配置或调度**
- 配套文件：`api_test_report_v2.md`、`api_test_results_v2.json`、`audit_findings.md`、`implementation_plan.md`、`audit_changelog.md`

## 0. 一句话结论

**当前系统不需要"接更多 API"，需要先修自己的数据链路。** 第一轮提出的三条接入建议（EID 校验、EM-03 盘中估值、自建估值）在本轮复核后只剩"EID 作校验源"一条成立；同时发现现有跨源校验的通过率被容差和上游中间态共同放大，**发布链路自 2026-12-04 起已完全停摆**。

## 1. 现有链路（真实源码）

```
config/source_registry.yaml (18 源)
  → fundana/fetch/http.py::Fetcher.get/post_form      # 限速、重试、raw_object、fetch_log、source_state
  → fundana/fetch/parsers.py::parse_*                 # 每源一个解析器
  → fundana/collect.py::collect_*                     # 落 src_* / fund_* 表
  → fundana/fuse/identity.py::fuse                    # 名录融合，INSERT INTO fund（87 行）
  → fundana/validate/cross.py::check_daily            # nav_cross_check（398,916 行）
  → fundana/freshness.py::assess                      # 覆盖率 ≥90% 的有效净值日
  → fundana/screen/engine.py::run_screen              # 再算一次 freshness（1156-1158）
  → fundana/publish/guard.py::precheck                # as_of/状态/空榜/重复
  → fundana/publish/commit.py + pointer.py            # 原子发布 + 指针
```

### 1.1 注册表里的 18 个源（`config/source_registry.yaml`）

`em_directory`(4)、`em_status_snapshot`(14)、`em_jbgk`(25)、`em_pzd`(36)、`em_nav_snapshot`(47)、`em_rank`(57)、`em_jjfl`(68)、`dj_nav`(79)、`em_lsjz`(90)、`em_gmbd`(101)、`em_jjjl`(112)、`em_zqcc`(123)、`em_zqcc_year`(134)、`em_index_kline`(145)、`tx_index_kline`(156)、`csrc_lifecycle`(167)、`csrc_lifecycle_pdf`(178)、`cb_new_composite`(189)。

**本项目已在用**：`em_pzd`（主源，写 `fund_nav_daily` 10,239,458 行）、`em_b1`/`em_b1_prev`（落库别名 → `em_nav_snapshot`，180,593 + 14,809 行）、`dj_nav`/`em_lsjz`（**只做校验，从不写 `fund_nav_daily`**）、`em_index_kline`/`tx_index_kline`（指数）、`csrc_lifecycle`（生命周期）。

### 1.2 已存在的关键基础设施（第一轮方案重复建设的地方）

| 能力 | 现状 | 证据 |
|---|---|---|
| 源健康状态 | **`source_state` 已存在**，按 `(source_id,key)` 细化到单基金 | 100,790 行；列 `last_attempt_at/last_success_at/last_status/consecutive_failures/cooldown_until/last_raw_sha256/last_error` |
| 失败计数 | `db.update_source_state`（`db.py:197-216`）：成功清零，失败 +1；**一次 `get()` 的多次重试只在最后一次记账**（`http.py:136/177`），不会重复累计 | 代码 |
| 缓存有效性 | `http.py:84-98` `is_fresh`：`last_status != "ok"` 直接返回 None，坏响应不会被当缓存命中 | 代码 |
| 解析失败回撤 | `http.py:269-277` `mark_business_failure` → `invalidate_source_state` | 代码 |
| 健康汇总 API | `api/api_health.py:164-239` 按 `source_id` 聚合 `consecutive_failures`/`cooldown_until` | 代码 |
| 缺口队列 | `nav_gap_queue` 表 + `ops_health.mark_gap/take_gaps/gap_stats` | 表存在但 **0 行**（见 P2-04） |

**结论：不要新建 `source_health` 表。** 第一轮方案里那张表 90% 的字段 `source_state` 已有，另建一张只会制造两套真相。

## 2. 结构性缺口（按严重度）

### P0-01 同一次 daily 内两处 freshness 计算，as_of 会打架

- `daily.py:171`：`as_of = freshness.effective_nav_date(...) or nav_date`（07:30:07，universe 8,240 → 12-07 覆盖 90.95% → as_of=**2026-12-07**）
- `screen/engine.py:1156-1158`：`fresh = freshness.assess(...); as_of = fresh.get("as_of")`（07:32:24，fuse 已把 universe 抬到 8,754 → 12-07 覆盖 88.68% → as_of=**2026-12-04**）
- `publish/guard.py:86-92`：比对 `screen_run.nav_as_of` 与传入 `as_of` → `as_of_mismatch` → 发布被拦。

实测后果（run `20261208T073001-daily-ab8b5c`）：

| 阶段 | 事实 |
|---|---|
| metrics | funds 8,256，computed 8,116，as_of 2026-12-07 |
| screen | run `20261208T073224-screen-75f289`，nav_as_of=2026-12-04，metric_as_of=2026-12-07，base_pass=**0**，formal=**0** |
| screen_decision | L1 8,675 / L2 84；`metric_lookahead` **6,752 只**（as_of=12-04 看到 `fund_metric.end_date=12-07`） |
| publish_precheck | failed：`as_of_mismatch: screen_run nav_as_of=2026-12-04 != as_of=2026-12-07` |
| 结果 | 12-04 之后**再无成功发布**；scheduler 容器 `unhealthy`、FailingStreak=170 |

### P0-02 覆盖率分母包含"刚发现、还没有净值历史"的基金

- `fuse/identity.py:87` 在 07:32:08 批量 `INSERT INTO fund`，12-08 新增 **514 只**（`first_seen_date='2026-12-08'`，278 只有任意净值、269 只有 12-07 净值）。
- 排除这 514 只：universe 8,240，12-07 覆盖 **90.95%** → 有效日 12-07。
- 纳入这 514 只：universe 8,754，12-07 覆盖 **88.68%** → 有效日退回 12-04。
- 即：**每次名录扩容都会把有效净值日往回拉**，这是结构性的，不是偶发。

### P0-03 跨源校验的"通过"里混着日期错位

- `cross.py:143-153` 的 `date_lag` 救援只比对 `latest[code]`（库内最新净值日），不比对 `sd + 1`；当上游 A 的值已前进一天、日期列还停在旧日期时，`compare(a, b)` 实际是**跨日比较**，被 1% 相对容差放过，记成 `pass`。
- 实测：`field='unit_nav'` 193,037 行中，**7,502 行只靠相对容差通过**，其中 **7,501 行**来自同一对 `em_status_snapshot × em_nav_snapshot`。
- 抽样核对（4 只）：`business_date=2026-12-04` 的行，`value_a` = 12-03 的净值、`value_b` = 12-02 的净值。
  - 720003：1.8749（12-03）vs 1.8809（12-02）
  - 690002：1.3917（12-03）vs 1.3847（12-02）
  - 890011：1.1018（12-03）vs 1.1046（12-02）
  - 960029：1.2260（12-03）vs 1.2270（12-02）
- 因此"pass 375,905 / 97%+"不能当作数据质量证据；它同时被两件事放大：1% 相对容差 + 未识别的中间态。

### P1-01 `fund_metric` 单行覆盖，破坏 PIT

`fund_metric` 主键维度是 `(fcode, period_days, formula_contract)`，每次重算覆盖 `end_date`。12-08 的分布：12-07 有 67,446 行、12-04 只剩 4,419 行。任何 `as_of` 不等于"最近一次计算日"的筛选，要么取不到指标，要么被判 `metric_lookahead`——这正是 P0-01 里 6,752 只被拒的直接机制。

### P1-02 空榜不硬失败

`guard.py:101-103` 只在**所有榜单合计为 0** 时拦。`base_pass=0` 但榜单仍有历史遗留行时，可以写出"指标日 12-07、净值日 12-04、base_pass=0"的报告而不报错。

### P1-03 健康检查把"业务失败"当"进程不健康"

`deploy/docker/scheduler.py:214-220`：`last_exit != 0` → `--check` 返回 1 → 容器 unhealthy。业务失败（发布被门禁拦）与进程健康是两件事，混在一起会让"每天 07:30 必然 unhealthy"成为常态噪声，真正的进程故障反而淹没。

### P1-04 `em_lsjz` 的 `pageSize` 静默截断

实测 ps=50/100/200 都只返回 20 行且 HTTP 200。当前 registry 固定 20、且只作校验源，暂无损害；但任何"调大 pageSize 回补"的改动都会静默少取。

### P1-05 货币基金字段语义冲突（潜在污染）

`em_lsjz` 对 000198 返回 `DWJZ=0.2189`（万份收益）、`LJJZ=0.7760`（七日年化）。`validate/cross.py:230 _parse_lsjz` 直接按单位净值解析。当前宇宙只有债基，未触发；扩池前必须加类型门。

### P1-06 前端来源标签缺两个值

`web/app.js:174-175` 的 `NAV_SOURCE_LABELS` 只有 `em_pzd/dj_nav/em_lsjz`，缺 `em_b1`/`em_b1_prev` → 页面上直接显示内部枚举名。后端侧 `data_health.py:105-107` 已有 `SOURCE_ALIASES` 处理别名，前端没有对齐。

### P2 级（详见 `audit_findings.md`）

- `publish/gate.py:533-535` 仍写死"fundgz 已下线、系统不提供实时估值"，与 EM-03 存在的事实脱节，属过期文案。
- `nav_gap_queue` 0 行：`ops_health` 的入队/取队代码齐全，但库里从未有记录，需确认 watchdog 是否真的在跑（**待验证**）。
- EID 解析四个陷阱（dict 行、成对空行、GBK、货基 gainPer）——不修就会静默取空。
- EID 不含清盘基金。

## 3. 接口必要性矩阵（接 / 不接 / 只校验）

| 接口 | 定位 | 决策 | 理由 |
|---|---|---|---|
| EM-01 `pingzhongdata` | 主源（全量净值） | **保持** | 已在用，572KB/只，字段最全 |
| EM-02b `lsjz` | 校验源 / 短窗回补 | **保持校验，回补需改造** | pageSize 上限 20；货基语义冲突；必须按日期窗切片 |
| DJ-03 `djapi/nav/history` | 第二校验源 | **保持** | size=1000 单页；403 时降级 em_lsjz |
| EID-01 | **官方裁判源** | **新增（按需调用）** | 与 em_b1 逐位一致；只查 mismatch 复核，不进日常批量 |
| EM-03 | 盘中估值 | **不接** | 主动债基 0/218；指数类 GSZ 静态；对筛选零价值 |
| TX-01/TX-02 | 应急单点/批量 | 不新增 | 与 EM 同值，无增量信息 |
| TX-03 | 短窗回补 | 可选 | 只回最近 2000 根，无 growth_pct，不能替代主源 |
| DJ-09 | 派生指标/排名 | 不接 | 口径不可控，禁止进榜单 |
| SN-01 | 场内行情 | 条件接 | 只有做 ETF 折溢价才需要，且必须与同日正式净值配对 |
| SN-02 / THS-01 / TX-04 / DJ-02/04/05/06/07/08 | 其他 | 不接 | 与现有源重复或对债基筛选无价值 |
| TX-05 / EM-02 | 下线/空壳 | 移除 | 无可恢复迹象 |

**主源不变**：`em_pzd`（全量）+ `em_b1`（当日快照）。**校验层**：`dj_nav`/`em_lsjz`（日频抽样）+ EID（争议裁决）。**不新增任何写入 `fund_nav_daily` 的源**——这是本轮最重要的架构结论：净值写入路径越单一，可追溯性越强。

## 4. 数据模型：如果将来要接估值

前提：**只有 EM-03 被证明有信号时才建表**。当前不建。若未来要建，设计约束如下（与第一轮方案的差异已标注）：

```sql
-- 迁移编号从 0044 起（现有最大 0043_publication_attempt.sql）
CREATE TABLE fund_estimate (
  fcode        TEXT NOT NULL,
  trade_date   TEXT NOT NULL,          -- 估值所属交易日（上游 PDATE/GZTIME 推导）
  provider     TEXT NOT NULL,          -- 'em03' | 'self_model'
  method       TEXT NOT NULL,          -- 'em03_intraday' | 'self_duration'
  gsz          REAL,                   -- 估值净值
  gszzl_pct    REAL,                   -- 估值涨跌幅
  base_nav     REAL,                   -- 估值所依据的正式净值
  base_nav_date TEXT,                  -- 该正式净值的日期（必须显式，禁止隐含）
  quote_time   TEXT,                   -- 上游报价时间（GZTIME）
  observed_at  TEXT NOT NULL,          -- 本系统首次观测时间（≠ 披露时间）
  fetched_at   TEXT NOT NULL,          -- 采集完成时间
  raw_sha256   TEXT,
  status       TEXT NOT NULL,          -- ok|not_supported|expected_empty|stale|partial
  PRIMARY KEY (fcode, trade_date, provider, method)
);
CREATE INDEX idx_fund_estimate_day ON fund_estimate(trade_date, provider);
```

与第一轮方案的差异：

1. **加了 `base_nav`/`base_nav_date`**：不知道估值基准是哪一天的净值，就无法解释误差，也无法防止"用过期净值算折溢价"。
2. **加了 `observed_at` 与 `fetched_at` 两个时间**：`observed_at` 只能叫"系统首次观测时间"，**不得**在 API 里显示为"基金公司披露时间"（拿不到真实披露时刻）。
3. **`status` 落在行上**，不是落在源上：同一批次里 218 只 `not_supported` + 30 只 `ok` 是正常状态，不能因此熔断整个源。
4. **不加 `estimated` 布尔位**：第一轮方案里"表里没有 estimated 字段、采集却写 estimated=1"的矛盾，用 `provider/method` 两个字段消解——是否估值由 `provider != 'official'` 判定，避免布尔位与来源打架。
5. 幂等：`INSERT ... ON CONFLICT(fcode,trade_date,provider,method) DO UPDATE`，重跑同一天不膨胀；历史行不删（与 `fund_nav_daily` 的 revision 机制一致）。

**隔离红线（必须写进代码与测试）**：`fund_estimate` 不得出现在 `screen/`、`rank`、`publish/gate` 的正式计算路径里；只允许 `api` 的展示层读取，并在响应里带 `data_kind='estimate'`。

## 5. 健康状态机（复用 `source_state`，不新建表）

### 5.1 状态枚举映射

| 业务状态 | 是否计入 `consecutive_failures` | 现有机制 |
|---|---|---|
| SUCCESS | 否（清零） | `update_source_state(success=True)` |
| NETWORK_ERROR | 是 | `http_error/timeout` |
| RATE_LIMITED | 是（但应触发 `cooldown_until`） | 需新增分支（当前无 429 专门处理） |
| AUTH_REQUIRED | 是（且应告警，不重试） | 需新增 |
| BUSINESS_ERROR | 是 | `mark_business_failure` |
| SCHEMA_CHANGED | 是（解析失败） | `mark_business_failure` |
| **NOT_SUPPORTED** | **否** | **需新增：写入行级 `status`，源级不计失败** |
| **EXPECTED_EMPTY** | **否** | 同上 |
| STALE | 否（记 `last_success_at` 不更新即可） | 已有 `is_fresh` 语义 |
| PARTIAL | 否（源级 ok，行级 mixed） | 需新增统计字段 |

### 5.2 关键规则（每条对应一个可测用例）

1. **源级与能力级分离**：`source_state` 的 key 已经是单基金；再往上加一层 `(source_id, capability)` 聚合即可，不建新表。
2. **单只基金异常不误伤源**：只有当同一 `capability` 下 `fail/total > 50%` 且 `total >= 20` 时才升级为源级失败。
3. **批量部分成功**：`PARTIAL` 不计失败；但若 `ok==0` 且返回行数 > 0（全是 not_supported），记 `EXPECTED_EMPTY`，不计失败。
4. **重试不重复计数**：现有实现只在最终失败记账（`http.py:136/177`），保持；新增分支必须沿用同一位置。
5. **并发竞争**：`update_source_state` 是 `INSERT ... ON CONFLICT DO UPDATE` 单语句，SQLite 下由写锁串行化；不要改成"先读后写"。
6. **半开探测**：`cooldown_until` 到期后只放 1 个请求（`is_fresh` 已会绕过缓存），成功即清零，失败则 `cooldown = min(2×prev, 30min)`。
7. **恢复洪峰**：半开成功后不要立刻全量重放，按 `nav_gap_queue` 的 `ORDER BY gap_date, attempts` 限流（`take_gaps(limit=200)` 已具备）。

### 5.3 必须有的边界测试

```
T1 单基金 NOT_SUPPORTED × 100 次 → 源 consecutive_failures 仍为 0
T2 20 只里 11 只 BUSINESS_ERROR → 源级失败 1 次（>50%）
T3 20 只里 9 只 BUSINESS_ERROR → 源级不失败，行级记录
T4 一次 get() 重试 3 次全失败 → consecutive_failures +1（不是 +3）
T5 半开期并发 10 个请求 → 只放行 1 个
T6 恢复后 1,000 条积压 → 按 gap_date 升序、每批 200 放行
```

## 6. 容差机制重设计（有数据依据，不拍脑袋）

### 6.1 现状

`validate/cross.py:36-47`：`ok = delta_abs <= abs_tol or delta_rel <= rel_tol`（**OR**），默认 `NAV_ABS=0.001`、`NAV_REL=0.01`（`cross.py:18-22`）。

### 6.2 实测

| 规则（同一批 193,037 行） | 判 pass | 占比 |
|---|---|---|
| 现行 OR（0.001 / 1%） | 184,835 | 95.75% |
| 纯绝对 0.001 | 176,341 | 91.4% |
| 分档：`d<=0.0005` 或（`rel<=0.1%` 且 `d<=0.002`）→ pass；`d<=0.002` 或（`rel<=1%` 且 `d<=0.02`）→ review；否则 fail | pass 185,948 / review 6,716 / fail 373 | — |
| 更严：`d<=0.0002` 或（`rel<=0.05%` 且 `d<=0.001`）→ pass；`d<=0.001` 或（`rel<=0.5%` 且 `d<=0.005`）→ review；否则 fail | pass 182,199 / review 9,235 / fail 1,603 | — |

按净值分桶的 `delta_abs` 分位（说明"一个固定绝对阈值"必然错）：

| NAV 桶 | n | p50 | p90 | p99 | max |
|---|---|---|---|---|---|
| <1 | 12,583 | 0.000000 | 0.000500 | 0.006300 | 0.0179 |
| 1–2 | 179,014 | 0.000000 | 0.000100 | 0.003400 | 0.0830 |
| 2–5 | 1,083 | 0.000000 | 0.003000 | 0.033000 | 0.0843 |
| ≥5（场内 ETF，NAV≈110–121） | 357 | 0.019700 | 0.171000 | 1.099100 | 1.2350 |

NAV≥5 的 357 行几乎全是场内债 ETF 的"快照对快照"，1% × 120 = 1.2，正好把 1.235 的差异也放过去——**相对容差在高净值标的上等价于没有容差**。

### 6.3 建议

1. **改成 AND 语义 + 双阈值**：`delta_abs <= abs_tol AND delta_rel <= rel_tol`（两者都要满足），但按净值分档给 `abs_tol`：
   - NAV < 2：`abs=0.0005`、`rel=0.1%`
   - 2 ≤ NAV < 5：`abs=0.002`、`rel=0.2%`
   - NAV ≥ 5：`abs=0.01`、`rel=0.1%`
2. **引入三态**：`pass / review / mismatch`。`review` 不进门禁、但进报表与告警，避免"要么放过要么拦死"。
3. **先修日期错位再谈容差**：在 `cross.py:143-153` 增加"a 是否等于 `sd+1` 的净值"判断，命中则记 `date_lag`。不修这一条，任何阈值调整都是在调一个失真的分布。
4. **同源对不算跨源**：`em_status_snapshot × em_nav_snapshot` 是同一供应商的两个端点，应标 `same_vendor`，只用于"内部一致性"，不计入"跨源一致率"指标。

## 7. 门禁、调度、前端

| 风险 | 现状 | 建议 |
|---|---|---|
| 估值污染正式计算 | 无估值表，暂无风险 | 建表时加红线：`screen/rank/gate` 只读 `fund_metric`/`fund_nav_daily`；用测试锁死（`tests/test_estimate_isolation.py`） |
| 回滚靠关 `require_cross_check` | 第一轮方案 | **否决**。改用 `features.estimate_enabled=false` 的独立开关，主路径完全不受影响 |
| 估值缺失阻断发布 | 未发生 | `gate` 只对"正式净值"设门禁；估值缺失只能是 `warn`，且必须带 `data_kind` |
| 采集任务影响 daily | scheduler 单线程串行 | 估值若接，必须独立进程/独立容器，且**只读** `fund_nav_daily`，不写 |
| 折溢价用过期净值 | 未实现 | 若做，必须用 `base_nav_date == trade_date` 的净值；取不到就不显示，禁止用昨日净值冒充 |
| 前端口径 | `NAV_SOURCE_LABELS` 缺 `em_b1` | 补标签；估值展示必须与正式净值分色、分表、带时间 |
| 排序/回测误读估值 | 无估值表 | 建表后加静态检查：`grep -r fund_estimate fundana/screen fundana/rank` 必须为空 |

## 8. 主动债基自建估值：可行性（本轮只研究）

### 8.1 现有数据（实测）

| 数据 | 现状 | 是否够用 |
|---|---|---|
| 债券持仓明细 | `fund_holding_bond` 1,900,540 行，7,928 只基金，最新 2026Q3（7,897 只，7,751 只 ≥5 只债券） | **季度滞后**，最长 4.5 个月 |
| 持仓分类 | `bond_class`：convertible 1,111,926 / other 405,123 / rate 329,113 / credit 54,378 | **分类可疑**（转债占 61%，与债基实际持仓不符，疑为名称启发式） |
| 仓位合计 | 最新期 `sum(pct_nav)` 均值 70.5%，max 312.2% | 含杠杆与重复，不能直接当权重 |
| 久期 | **无**。`fund_holding_policy` 只有 `structured_days/name_inferred_days/effective_days`（封闭期），不是组合久期 | 缺 |
| 信用评级/利差 | **无** | 缺 |
| 票息 | **无** | 缺 |
| 债券指数 | `market_index_daily` 仅 4 条：`CBC_CFZS_00`（6,234）、`000012`（5,778）、`000013`（5,710）、`000832`（3,455） | 只有 3 条中债/中证指数，**无分评级、无曲线、无久期指数** |
| 个券价格/估值 | **无**（只有持仓名称与代码，无价格序列） | 缺 |
| 杠杆/现金 | 无独立字段 | 缺 |

### 8.2 结论：**暂缓，不建议现在做**

理由（按重要性）：

1. **没有个券价格**：持仓只有 `bond_code/bond_name/pct_nav`，没有价格或估值变动，无法把"持仓"变成"净值变化"。
2. **没有久期与评级**：无法把指数收益映射到组合，只能用"债券仓位 × 综合指数收益"这种粗近似，误差会大于债基本身的日波动（债基日波动常在 0.05% 量级）。
3. **持仓滞后 1–4.5 个月**：季度披露 + 披露延迟，期间调仓完全不可见；用它做"当日估值"，误差来源不是模型而是数据。
4. **分类不可信**：convertible 占 61% 明显失真，连"利率债/信用债"都分不准，谈不上分桶建模。
5. **指数覆盖太薄**：4 条指数无法覆盖信用利差、期限结构。

**如果一定要做**，唯一有意义的形态是"**事后归因**"（用季度持仓 + 指数收益解释已发生的净值），而不是"**事前估值**"。前者可以验证，后者只会产出虚假精确度。

## 9. 与第一轮方案的差异（摘要）

| 第一轮建议 | 本轮结论 |
|---|---|
| 新建 `source_health` 表 | **否决**：`source_state` 已具备，按能力级聚合即可 |
| GSZ=null 记源失败 | **否决**：会产生 218 只/轮的假熔断；改为行级 `not_supported` |
| EM-03 接盘中估值（P1） | **降级为不接**：GSZ 静态、主动债基零覆盖 |
| EID 判 STALE、不接 | **推翻**：EID 是官方裁判源，按需接入 |
| 回滚 = 关 `require_cross_check` | **否决**：改用独立 feature flag |
| 容差 0.001/1% 保持不变 | **否决**：改 AND 语义 + 分档 + 三态，且必须先修日期错位 |
| 自建估值 P2 | **暂缓**：数据基础不足（见 §8） |
| 未提及发布链路 | **新增 P0**：同轮双 freshness + 分母抖动导致发布停摆 |

---

**本文件不包含代码改动。** 可执行任务见 `implementation_plan.md`。
