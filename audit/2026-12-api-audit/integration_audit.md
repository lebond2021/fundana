# 现有基金项目 × 免费 API 接入审计（2026-12-08）

> 范围：只做审计与方案，未修改任何业务代码（复核方式：audit 目录外、全仓今天的 mtime 为 0 —— 见第 13 节）。
> 所有 file:line 均为本次逐个打开当前文件核对；所有外部接口结论来自 audit/2026-12-api-audit/ 的真实请求证据。

## 1. 结论摘要

1. **净值侧不需要新增主源。** 现有 em_pzd（全历史）+ em_nav_snapshot（当日全市场快照）已经覆盖，且与腾讯/蛋卷在 8 个样本上零分歧。新增源的价值只在**故障切换**与**晚间早到**，不在准确性。
2. **实时估值是「分层可解」，不是「完全无解」——但只对你的次要标的有效。** TX-05 已业务下线；EM-03 经交易时段三轮复测确认是**活的盘中估值**（GZTIME 随采样推进：09:19 盘前=前一日 15:00 → 09:30=09:27/09:28 → 09:47-09:49=09:47/09:48，逐基金错峰、滞后墙钟约 2 分钟），但覆盖分层：指数/ETF/联接类 82%（70/85），主动基金 1.8%（2/114）。**结论：债券指数基金可以接 EM-03 出盘中估值；主动债基（筛选主战场）只能放弃盘中口径或自建模型。**
3. **现有跨源核对框架可以直接复用扩展**：nav_cross_check（0011_batch_a_trust.sql:2）+ validate/cross.py 已实现容差、soft_lag、mismatch 不静默择优、degraded 降级，缺的只是「第二源不是只用于抽样」。
4. **真正的工程缺口是三处**：① nav_source 新增值会撞 data_health.SOURCE_ALIASES（data_health.py:105-108）与前端 NAV_SOURCE_LABELS（web/app.js:174-175）的白名单；② 接口静默失效（HTTP 200 + 业务错误码）没有统一的语义校验点，EM-02/TX-05 就是活例；③ 全库没有任何估值表，gate.py:532-534 只能固定写 warn。

## 2. 现有取数架构（测绘结果）

~~~
config/source_registry.yaml (18 源: url / parser / ttl / rate_qps)
  -> config.py SourceSpec:16-26 / load:92-108
  -> Fetcher (fetch/http.py:60)          daily.py:87 构造
       get(source_id, key, force)        http.py:100
         build_url                       http.py:72
         is_fresh (缓存命中)              http.py:84 / 106-112
         RateLimiter.wait                http.py:39 / 46
         重试 / 5xx / 空响应判定          http.py:121 / 129 / 140 / 155
         put_raw + log_fetch             http.py:163 (db.py:157 / 182)
  -> collect_* (collect.py) -> parsers.parse_* (parsers.py) -> INSERT -> commit
  -> daily.py 阶段编排 -> publish/guard.py -> publish/builder.py
~~~

daily.py 阶段顺序（run:59）与本次相关的 5 段：

| # | stage | 行号 | 现状 |
| --- | --- | --- | --- |
| 5 | snapshot | daily.py:117 | collect_nav_snapshot（em_nav_snapshot 全市场，写 nav_source=em_b1） |
| 6 | nav_backfill | daily.py:132 | backfill_nav_gaps，唯一手段是逐只 pzd（572KB/只） |
| 7 | nav_gap_queue | daily.py:160 | 缺口队列，消费仍走 collect_pzd_one |
| 8 | cross_check | daily.py:192 | cross.check_daily：E3 状态快照 vs B1 净值快照 |
| 9 | metrics | daily.py:219 | metrics_engine.compute_fund |

净值写入点（共 5 处，值是硬编码字符串）：

| 位置 | nav_source 值 |
| --- | --- |
| collect.py:325（pzd_nav_rows 落库） | em_pzd |
| collect.py:625 | em_b1 |
| collect.py:651 | em_b1_prev |
| validate/cross.py:55 | 只写 nav_cross_check，不写 fund_nav_daily |
| 测试夹具若干（tests/） | test |

`fund_nav_daily` 无 CHECK 约束（0001_init.sql:286），nav_source 是自由 TEXT；但 data_health.py:105-108 的 SOURCE_ALIASES 与 web/app.js:174-175 的 NAV_SOURCE_LABELS 是白名单，新值会显示为裸枚举名或被判「未注册来源」。

## 3. 逐 endpoint 接入判定（21 项）

| ID | 实测 | 现状 | 建议 | 优先级 |
| --- | --- | --- | --- | --- |
| TX-01 | PASS | 未接 | **接入**：当日单只净值快速通道 + pzd 失败时的兜底 | P0 |
| TX-02 | PASS | 未接 | 不单独接（与 TX-01 同后端），仅用作 TX-01 的批量形态 | — |
| TX-03 | PASS | 未接 | **接入（受限）**：只在 pzd 与 em_lsjz 都失败时做最后兜底，且只补最近 N 天 | P2 |
| TX-04 | PASS | 未接 | 暂不接：基金搜索目前是本地 LIKE（insights.py:54），可作外部补全候选 | P2 |
| TX-05 | BLOCKED | 未接 | **不接**（上游下线），但要把它写进 gate 的 note，替换「fundgz 已下线」这一过时表述 | P1 |
| DJ-01 | PARTIAL | 未接 | 不接：档案字段与 em_jbgk/pzd 重叠，货基还返回 600001 | — |
| DJ-02 | PASS | 未接 | 可选：资产配置与持仓文本，与 pzd assetAllocation 同事实 | P2 |
| DJ-03 | PASS | **已接** | 现状只服务抽样校验（cross.check_sample:254），建议提升为**第二净值源**（当日单只） | P1 |
| DJ-04 | PASS | 未接 | 不接：复权收益曲线，口径与单位净值不同，易污染 | — |
| DJ-05 | PASS | 未接 | 可选：年度业绩/回撤，报告增强项 | P2 |
| DJ-06 | PASS | 未接 | 可选：资产比例快照（季报口径） | P2 |
| DJ-07 | PASS | 未接 | 可选：经理任期（与 em_jjjl 重叠） | P2 |
| DJ-08 | PASS | 未接 | 不接：交易规则，不是净值 | — |
| DJ-09 | PASS | 未接 | **接入**：一次拿净值+区间收益，适合单只详情页 | P1 |
| EID-01 | STALE | 部分（同域只做公告目录） | **接入为官方背书源**：只写 nav_cross_check，不写 fund_nav_daily | P1 |
| THS-01 | PARTIAL | 未接 | **不接**：6.2MB/请求、date 语义未定，收益不足以抵成本 | — |
| SN-01 | PASS | 未接 | **接入**：场内 ETF/LOF 行情（新表），用于折溢价，不碰净值 | P1 |
| SN-02 | PARTIAL | 未接 | 不接：KLC 需自写解码器，与 SN-01 重复度高 | — |
| EM-01 | PASS | **已接** | 保持主源地位 | — |
| EM-02 | EMPTY | 未接 | **标记弃用**：写进 source_registry 注释，避免以后有人再试 | P1 |
| EM-02b | PASS | 部分（em_lsjz 只服务抽样） | **提升**为历史回补的第二手段（4.5KB/只 vs pzd 572KB/只） | P0 |
| EM-03 | PARTIAL | 未接 | **指数/ETF/联接类接盘中估值**（estimated 标签，不进排序）；主动基金无值，不指望 | P1 |

## 4. 数据模型改造方案

### 4.1 新增迁移（下一个编号是 0044，现有到 0043_publication_attempt.sql）

~~~sql
-- 0044_source_health.sql：源级健康与熔断状态（容灾调度的事实依据）
CREATE TABLE IF NOT EXISTS source_health(
  source_id    TEXT PRIMARY KEY,
  consecutive_failures INTEGER NOT NULL DEFAULT 0,
  last_ok_at   TEXT,
  last_fail_at TEXT,
  last_error   TEXT,
  state        TEXT NOT NULL DEFAULT 'ok',   -- ok|degraded|open（open=熔断）
  opened_at    TEXT,
  updated_at   TEXT NOT NULL
);

-- 0045_fund_estimate.sql：盘中/收盘估算（只有自建模型才写这张表）
CREATE TABLE IF NOT EXISTS fund_estimate(
  fcode        TEXT NOT NULL,
  as_of_date   TEXT NOT NULL,        -- 估算针对的业务日
  as_of_ts     TEXT NOT NULL,        -- 采样时刻（ISO，含时区）
  est_unit_nav REAL,
  est_growth_pct REAL,              -- 百分点
  method       TEXT NOT NULL,        -- em03_intraday|index_mapped|duration_model|em03_close
  source_id    TEXT NOT NULL,        -- em03_valuation|self_model
  confidence   REAL,                 -- 0..1，模型自评
  raw_sha256   TEXT,
  PRIMARY KEY(fcode, as_of_date, as_of_ts, method)
);
CREATE INDEX IF NOT EXISTS idx_fund_estimate_date ON fund_estimate(as_of_date);

-- 0046_market_quote_snapshot.sql：场内 ETF/LOF 行情（SN-01）
CREATE TABLE IF NOT EXISTS market_quote_snapshot(
  symbol     TEXT NOT NULL,      -- sh510300 / sz159915
  ts         TEXT NOT NULL,      -- ticktime 或采样时刻
  trade      REAL, pricechange REAL, changepercent REAL,
  settlement REAL, buy REAL, sell REAL,
  volume     REAL, amount     REAL,
  source_id  TEXT NOT NULL, raw_sha256 TEXT,
  observed_at TEXT NOT NULL,
  PRIMARY KEY(symbol, ts)
);
~~~

**为什么不动 fund_nav_daily**：主键是 (fcode, nav_date)，一张表同时承载「正式净值」与「估算」会让 metrics/榜单口径无法区分真假。估算是**另一类事实**，必须独立成表，并由 API 层显式标注 estimated=true。

### 4.2 source_registry.yaml 新增条目（保持现有 18 条不变，追加）

~~~yaml
tx_nav_snapshot:
  domain: nav
  url: "http://qt.gtimg.cn/q=jj{code}"      # 批量: q=jj110022,jj000001,...
  parser: parse_tx_nav
  ttl: 300
  rate_qps: 4
dj_detail:
  domain: nav
  url: "https://danjuanfunds.com/djapi/fund/derived/{code}"
  parser: parse_dj_derived
  ttl: 600
  rate_qps: 2
csrc_nav_disclose:
  domain: validation
  url: "http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do"
  parser: parse_csrc_nav
  ttl: 3600
  rate_qps: 0.15          # 翻页需 >=6s 间隔
em03_valuation:
  domain: valuation
  # 实测可用形态（2026-12-08）：按 FCODES 批量，一次 74~200 只；pageIndex/pageSize 无效
  url: "https://fundcomapi.tiantianfunds.com/mm/newCore/FundValuationLast"
  parser: parse_em_valuation
  params: "FCODES={codes}&FIELDS=FCODE,SHORTNAME,NAV,GZTIME,GSZZL,GSZ,PDATE"
  ttl: 300                 # 交易时段 5 分钟一轮
  rate_qps: 0.5            # 每批 >=2s
  coverage: "index/ETF/feeder 82%, active 1.8%"
sina_market_quote:
  domain: market
  url: "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData"
  parser: parse_sina_quote
  ttl: 60
  rate_qps: 1
~~~

注意：dj_detail / dj_profile / em_manager_list 这三个名字**已存在**于 config/field_policy.yaml:13/19-25/32，但 source_registry.yaml 里没有对应源——接入时应直接复用这些名字，避免出现两套命名。

## 5. 多源容灾、优先级、故障切换方案

### 5.1 分组与优先级（按字段而非按源）

| 字段 | 主源 | 第二源 | 第三源（仅兜底） | 说明 |
| --- | --- | --- | --- | --- |
| 当日全市场净值 | em_nav_snapshot（B1） | — | — | 一次请求覆盖全市场，本身就是最强形态 |
| 单只当日净值 | em_pzd | tx_nav_snapshot（TX-01） | dj_detail（DJ-09） | pzd 572KB/只，TX-01 89B/只 |
| 单只历史净值 | em_pzd | em_lsjz（EM-02b） | tx_history（TX-03，最近 2000 根） | pzd 失败才降级 |
| 官方背书 | — | — | csrc_nav_disclose（EID-01） | 只做校验，滞后 1 交易日 |
| 资产配置/持仓 | em_pzd.assetAllocation | dj_profile（DJ-02） | — | 同事实不同上游 |
| 盘中估值 | **无** | em03_valuation（指数/ETF/联接当日盘中，GZTIME 即 as_of） | 自建模型（主动债基） | 见第 7 节 |
| 场内价格 | sina_market_quote（SN-01） | — | — | 仅 ETF/LOF |

**关键判断：不按源做「全站切换」，按字段做。** 净值主路径（B1 全市场快照 + pzd 全历史）已经过一年运行，跨源核对零分歧，切源只会引入新 bug；需要容灾的是**单只失败**（pzd 偶发 provider_null）与**整站静默失效**（EM-02/TX-05 那类 200 但空载荷）。

### 5.2 故障切换状态机

~~~
   fetch 成功 & payload 语义校验通过
        -> source_health.state=ok, consecutive_failures=0

   HTTP ok 但 payload 语义失败（解析 0 行 / 关键字段全 null）
        -> 视为 fail（复用 fetcher.mark_business_failure 的语义）

   连续失败 1 次 : state=ok        -> 单次降级，本次请求换下一优先源，不改状态
   连续失败 3 次 : state=degraded  -> 后续请求先走下一优先源，主源本轮只探测一次
   连续失败 6 次 : state=open      -> 熔断，主源停用 30 分钟（opened_at 记录），到期半开探测
~~~

落地位置：新增 fundana/fetch/health.py（纯函数 + 一次 upsert），在 collect.py 的每个 collect_* 出口调用；daily 阶段新增 source_health 汇总写 run_stage。**不改 Fetcher 的重试语义**（http.py:121），避免影响已有 840 项回归。

### 5.3 payload 语义校验（解决「200 但空」）

在 parsers 层加最小断言（不改解析逻辑，只加 fail-fast 判定）：

~~~python
# 示意：各 parse_* 返回前校验，空即抛 ParseError，由 collect 转 provider_null
if not rows:
    raise ParseError('no_rows')
if all(r['unit_nav'] is None for r in rows):
    raise ParseError('all_null_nav')
~~~

现状佐证：EM-02 的 12B 空壳、TX-05 的 47B offline、THS-01 部分行 net=null，都是「HTTP 200 + 业务空」；现有 collect_pzd_one（collect.py:287-289）已经在做类似分流，但只覆盖 pzd 一个源。

## 6. 数据一致性校验方案（复用现有框架，不重造）

现有资产（照抄 validate/cross.py 的纪律）：

- 容差：DEFAULT_NAV_ABS=0.001、DEFAULT_NAV_REL=0.01（cross.py:18-19）；收益 abs 0.5pp / rel 5%（:20-21）；soft_lag 5 天（:22）
- compare(a,b,abs,rel) 区分 missing / missing_a / missing_b / pass / mismatch（cross.py:36-47）
- mismatch 双值保留、不静默择优（模块 docstring 明写，:6）
- 第二源全不可用 -> degraded，门禁降 warning（gate.py:351 require_cross_check）

**扩展点（最小改动）：**

| 改动 | 位置 | 内容 |
| --- | --- | --- |
| 新增 field 维度 | nav_cross_check 已支持 field 列，无需迁移 | cross 侧写入 unit_nav / acc_nav / growth_pct 三类 |
| 新增 source 组合 | cross.py:267 现为 dj_nav -> em_lsjz 二级降级 | 扩为 dj_detail -> tx_nav_snapshot -> em_lsjz 三级 |
| 官方背书 | 新增 check_official(conn, business_date) | source_a=em_pzd / source_b=csrc_eid，滞后 >1 交易日一律记 soft_lag，不记 mismatch |
| 一致性报告 | api/quality.py:89 已统计 nav_cross_check | 加 by (source_a, source_b, status) 分组，前端质量页直接可见 |

**不要做的事**：不要用一致性结果自动覆盖已落库净值（会破坏 revision_no / raw_sha256 的可追溯性，collect.py:314-325 的修订阈值是唯一合法改写路径）。

## 7. 盘中实时估值：分层方案（2026-12-08 盘中复测后重写）

### 7.0 复测事实（推翻初版「EM-03 只是收盘估值」的判断）

| 采样时点 | 样本 | GZTIME 观测 | 说明 |
| --- | --- | --- | --- |
| 09:19 盘前 | 8 只 | 2026-12-07 15:00 | 开盘前仍是上一交易日收盘估算 |
| 09:30:33 | 8 只 | 2026-12-08 09:27 / 09:28 | 开盘 1 分钟后已切到当日 |
| 09:42:08 | 74 只混合 | 09:38 / 09:40 / 09:41 | 占比 40/74 |
| 09:47-09:49 | 8 只 | 09:47 / 09:48 | 与 09:30 那轮比前进约 20 分钟 |
| 09:51 | 74 只混合 | 09:48 / 09:49 / 09:50 / 09:51 | 与 09:42 同批比前进 10 分钟 |
| 09:42:2x | 199 只债券型 | 09:38 / 09:40 / 09:41 / 09:42 | 72/199 有值 |

结论三条：

1. **它是活的盘中估值**，逐基金错峰刷新（同批内跨 1-4 分钟），滞后墙钟约 2 分钟。
2. **覆盖分层**：名称含 指数/ETF/联接/LOF 的 85 只里 70 只有 GSZ（82%）；其余主动型 114 只里只有 2 只（1.8%）。
3. **只能按代码批量**：pageIndex/pageSize 无效（169B 单行），FCODES 74 只 286ms/10.7KB、199 只 289ms/28KB。

### 路径 B（P0，覆盖全部主动债基）：放弃盘中口径，改「最新已披露 + 披露时刻」

- 事实依据：主动债基在 EM-03 上无值（114 只样本仅 2 只）；债基净值通常当日 19:00–24:00 披露，项目已有 21:30 调度与 07:30 补跑（deploy/docker/scheduler.py）
- 改动：API 返回体补 disclosure_at（可由 raw_sha256/observed_at 派生采集时刻）；前端把「实时估值」字样改为「最新净值（YYYY-MM-DD 披露）」
- gate.py:532-534 的 valuation_unavailable 由固定 warn 改为三态：主动基金且无估算行 → warn；有当日估算行 → pass
- 成本：低（无新源、无新表）；风险：极低。**建议先做这条，它覆盖筛选主战场。**

### 路径 A（P1，只对指数/ETF/联接类）：接 EM-03 出盘中估值

- 采集：新增容器 fundana-estimate（**不要塞进 daily，也不要改 deploy/docker/scheduler.py 的 30s 心跳循环**），交易时段 09:35–15:00 每 5 分钟一轮；universe 分片 200 只/批，约 40 批 × 2s 频控 ≈ 80 秒/轮
- 落库：fund_estimate(method=em03_intraday, source_id=em03_valuation, as_of_date, as_of_ts=GZTIME 原值, estimated=1)
- 语义校验：GSZ 为 null / GZTIME 非当日 → 记 source_health 失败，不写空行（避免 EM-02 那种「200 但空」）
- 展示：仅对有 GSZ 的基金显示「盘中估算（09:41）」，列表加 estimated 角标；**榜单排序与筛选永不读 fund_estimate**（screen 侧 SQL 不带这张表即可硬保证）
- 成本：中（新容器 + 新表 + 前端角标）；风险：中低（口径已在 UI 标注）

### 路径 C（P2，需你拍板）：主动债基自建近似估值

- 已有素材：src_zqcc_holding（债券明细）、src_pzd_profile.asset_alloc_json、market_index_daily（国债/企债/转债指数，0018 迁移）
- 方法：久期 × 指数变动 + 信用利差线性近似，按季报持仓滞后 45 天写进 confidence
- 硬约束：fund_estimate 独立表、estimated=true / as_of_ts / method 三标签、**永不进入榜单排序与筛选**
- 成本：高（模型 + 验证 + 前端标注）；风险：中（用户误当官方净值）

我的建议：**先 B（零成本、覆盖主动债基）→ 再 A（指数类盘中值，收益明确）→ C 只在你明确要「主动债基盘中参考值」时再上**。

## 8. 具体改造清单（文件级，未执行）

| # | 文件 | 动作 | 优先级 |
| --- | --- | --- | --- |
| 1 | config/source_registry.yaml | 追加 5 条源（见 4.2），并在 em_lsjz 注记 EM-02 空壳、em_pzd 注记 TX-05 非替代 | P0 |
| 2 | fundana/fetch/parsers.py | 新增 parse_tx_nav（TX-01 字段位 5/6/7/8，GBK）、parse_dj_derived、parse_csrc_nav、parse_em_valuation、parse_sina_quote；并在 parse_pzd / parse_nav_snapshot 加空值断言 | P0 |
| 3 | fundana/collect.py | 新增 collect_tx_nav_one / collect_tx_nav_batch（每批 ≤50 只）与 collect_sina_quote；backfill 增加 em_lsjz 降级分支（747 起函数内） | P0 |
| 4 | fundana/fetch/health.py（新） | source_health 状态机 + upsert | P0 |
| 5 | fundana/daily.py | 在 snapshot 之后、backfill 之前插入 source_probe 阶段（探测主源，更新 health）；把 cross_check 扩为三级降级 | P1 |
| 6 | fundana/validate/cross.py | check_sample:267 降级链扩展；新增 check_official(conn, business_date) | P1 |
| 7 | fundana/data_health.py:105-108 | SOURCE_ALIASES 增加 tx_nav -> tx_nav_snapshot、csrc_eid -> csrc_nav_disclose 等 | P0（否则新源被判未注册） |
| 8 | web/app.js:174-175 | NAV_SOURCE_LABELS 补 em_b1 / em_b1_prev（现状缺失，会显示裸枚举名）/ tx_nav / em_lsjz | P0（纯展示） |
| 9 | fundana/api/server.py + api/decision.py | 新增 /api/v1/fund/{code}/estimate（读 fund_estimate，返回 estimated=true + as_of_ts + method + confidence） | P1 |
| 10 | fundana/publish/gate.py:532-534 | valuation_unavailable 改为按 fund_estimate 有无判定；note 更新为 TX-05 也下线 | P1 |
| 11 | fundana/migrations/0044..0046 | source_health / fund_estimate / market_quote_snapshot | P1 |
| 12 | tests/ | 新增 test_source_registry_tx_nav、test_source_health_state_machine、test_fund_estimate_contract、test_sina_quote_parse；扩展 test_cross 覆盖三级降级 | P0 |

## 9. 兼容性核对（落库/前端/调度）

| 关注点 | 现状 | 结论 |
| --- | --- | --- |
| fund_nav_daily 写入 | 5 处硬编码 nav_source（collect.py:325/625/651、cross.py 与测试） | 新增 tx_nav 只是新增一个值，无 CHECK 约束，**但**必须同步 data_health 别名 |
| 修订判定 | collect.py:314-325，unit_changed>1e-4、growth_changed>0.02 | TX-01 4 位小数与 pzd 4 位小数同精度，不会触发假修订；B1 6 位仍走原阈值 |
| 溯源 | data_health.PROVENANCE_TABLES:91-104 覆盖 12 张表 | 新表（fund_estimate / market_quote_snapshot）需加入 PROVENANCE_TABLES，否则溯源页显示不全 |
| 前端净值来源列 | web/app.js:2236 用 NAV_SOURCE_LABELS 映射 | 未加标签会显示 em_b1 这类内部名（现状已有此瑕疵） |
| 调度 | deploy/docker/scheduler.py 07:30/21:30 两窗口 | 估值/场内行情若做 5 分钟级采样，需独立线程或独立容器，不能塞进 daily；**不要改 30s 心跳循环** |
| 发布门禁 | gate.py:351 require_cross_check 默认 True | 引入三级降级后，degraded 仍应只记 warn；只有 mismatch 才 block（与现有一致） |
| API 缓存 | api/server.py:95 的 TTL 判定（已修 ttl<=0） | 估算接口 TTL 应显著小于净值（建议 60s），否则「实时」名不副实 |

## 10. 推荐接入顺序（三批）

**第一批（P0，低风险，可一周内完成）**
1. SOURCE_ALIASES / NAV_SOURCE_LABELS 白名单先行（否则任何新源都会显示异常）
2. TX-01 接入：当日单只净值 + pzd 失败兜底；EM-02b 提升为历史回补第二手段
3. payload 语义校验（空行/全 null 即 fail）+ source_health 状态机
4. 路径 B：估值口径改造（disclosure_at + gate.py:529-534 三态 + 前端「最新净值（YYYY-MM-DD 披露）」）
5. 回归：现有 840 项 unittest + 一次真实 daily（用临时 run_id）

**第二批（P1，需一次完整发布验证）**
6. EID-01 官方背书接入 nav_cross_check（滞后只记 soft_lag）
7. DJ-09 单只详情（净值 + 区间收益一次拿全），DJ-03 提升为第二净值源
8. SN-01 场内行情落地 market_quote_snapshot，前端加折溢价展示
9. 路径 A：EM-03 指数/ETF/联接类盘中估值（fund_estimate, method=em03_intraday，独立容器 5 分钟采样，不进 daily、不进排序）

**第三批（P2，取决于你的产品判断）**
10. 路径 C 自建模型（主动债基近似估值）、TX-03 兜底、DJ-02/DJ-05/DJ-06/TX-04 增强

## 11. 风险与回滚

| 风险 | 触发条件 | 缓解 | 回滚 |
| --- | --- | --- | --- |
| 新源静默失效 | TX-01 也走 TX-05 老路 | payload 语义校验 + source_health 熔断 | 单条 source_registry 条目置 enabled:false 即可，无需改代码 |
| 净值被估算污染 | 误把 fund_estimate 写进 fund_nav_daily | 独立表 + screen/metrics 不读该表 + 代码评审红线 | 删表即可，主路径无改动 |
| 跨源误报 mismatch | 容差设置不当（如对 6 位/4 位小数不分） | 沿用 0.001 / 1% 与 1e-4 修订阈值；先跑 shadow 一轮 | 关闭 require_cross_check（gate.py:351）恢复旧行为 |
| 前端展示错 | NAV_SOURCE_LABELS 漏配 | 白名单先行（第 1 步） | 纯展示层，回滚单文件 |
| 调度被拖慢 | 新采样塞进 30s 心跳循环 | 独立进程/容器 | 停掉独立容器，daily 不受影响 |

## 12. 需要你确认的三件事

1. **估值口径**：指数/ETF/联接类接 EM-03 出盘中值（打 estimated 标签、不进排序）吗？主动债基是否接受「只显示最新已披露净值 + 披露时刻」？若要主动债基盘中参考值，只能走路径 C 自建模型。
2. **许可合规**：本次实测所有接口都无 api_key、无授权声明，许可范围记 UNKNOWN。要不要只保留「已稳定运行一年」的东财系，把腾讯/蛋卷仅作为故障兜底（不落库、只比对）？
3. **THS-01**：6.2MB/请求 + date 语义未定，我判定不接。若你认为它有独家价值（如全市场分类一次拉全），我需要重新设计分页与语义验证。

---

## 13. 证据与文件

- API 实测：audit/2026-12-api-audit/api_test_results.json、evidence/、pcap.jsonl（124 条，0 次 HTTP 错误）
- API 报告：audit/2026-12-api-audit/api_test_report.md
- 源码测绘：audit/2026-12-api-audit/drafts/source_map.md（21 endpoint × 采集/解析/落库 file:line）
- **零改动复核**（git 二进制在本机不可用，改用 mtime 证明）：2026-12-08 当天 mtime 落在 fundana/、scripts/、config/、web/、tests/、deploy/、compose.yaml 等业务路径的文件数为 **0**；今天被写入的只有 audit/2026-12-api-audit/ 下的证据、探针与报告。复核命令：

~~~bash
.venv/Scripts/python.exe - <<'PY'
import datetime,pathlib
cut=datetime.datetime(2026,12,8).timestamp(); skip={".venv","var","reports","audit","__pycache__",".git","backup","inbox"}
hits=[str(p) for p in pathlib.Path(".").rglob("*") if not (set(p.parts)&skip) and p.is_file() and p.stat().st_mtime>=cut]
print(len(hits), hits[:10])
PY
~~~

- 本文所有 file:line：config/source_registry.yaml、fundana/collect.py、fundana/fetch/parsers.py、fundana/validate/cross.py、fundana/daily.py、fundana/data_health.py、fundana/publish/gate.py、web/app.js、fundana/migrations/0001_init.sql、0011_batch_a_trust.sql、0018_*.sql
