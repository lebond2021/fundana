# 外部基金 API endpoint × 现有实现映射（只读测绘）

- 仓库：`C:\Users\nick\Documents\fund`（Python 包在 `fund/`，项目名 fundana）
- 方式：只读源码 + 已落盘的探针证据（`fund/audit/2026-12-api-audit/evidence/<ID>/*.body`）。本文所有 `file:line` 均为本次逐个打开当前文件核对，未引用文档或记忆。
- 范围：21 个 endpoint（TENCENT 5、XUEQIU_DANJUAN 9、CSRC_EID 1、THS 1、SINA 2、EASTMONEY 3）。

## 0. 判定约定

| 结论 | 含义 |
| --- | --- |
| ALREADY_PRESENT | 该 endpoint 本身已在 `config/source_registry.yaml` 注册并落地到代码/表 |
| PARTIAL | 同一 provider、同一数据族已有实现，但接口/域名/路径不是这一个 |
| ABSENT | 无任何实现（含"策略里留了名字但源未落地"） |

两点先说明：

1. `config/source_registry.yaml` 实际 **18 条**（不是 19 条），逐条已核对：`em_directory`:4-13、`em_status_snapshot`:14-24、`em_jbgk`:25-35、`em_pzd`:36-46、`em_nav_snapshot`:47-56、`em_rank`:57-67、`em_jjfl`:68-78、`dj_nav`:79-89、`em_lsjz`:90-100、`em_gmbd`:101-111、`em_jjjl`:112-122、`em_zqcc`:123-133、`em_zqcc_year`:134-144、`em_index_kline`:145-155、`tx_index_kline`:156-166、`csrc_lifecycle`:167-177、`csrc_lifecycle_pdf`:178-188、`cb_new_composite`:189-200。
2. `config/field_policy.yaml` 里出现 `dj_detail`(:13)、`dj_profile`(:19/:21/:23/:25)、`em_manager_list`(:32) 三个名字，但 `source_registry.yaml` 中**不存在**这三个源——是策略预留、源未落地。

结论统计：**ALREADY_PRESENT 2 / PARTIAL 2 / ABSENT 17**。

## 1. 主表

| endpoint_id | provider | 结论 | source_id | 采集函数 file:line | 解析函数 file:line | 落库表 | 同源重复对象 | 口径风险 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| TX-01 | TENCENT | ABSENT | — | — | — | 无 | 无（`tx_index_kline` 仅同 provider，数据无关） | 文本 GBK 编码；样本中第 3/4 字段恒 `0.0000`（原估值位，已停更）；货币基金 000198 返回全 0 且日期为空；日增长率为百分点（2.9236 = +2.92%），不是小数 |
| TX-02 | TENCENT | ABSENT | — | — | — | 无 | 同 TX-01 | 与 TX-01 同构，只是 `q=` 多值；换行分隔，缺代码返回 `v_pv_none_match` |
| TX-03 | TENCENT | ABSENT | — | — | — | 无 | 无（与 `em_pzd` 同事实，不同上游） | 三列 `[日期, 单位净值, 累计净值]`，**无日增长率**（需自算）；早期为周频（110022 首行 20100827→20100903 间隔 7 天，近年才日频），不能当连续日频序列；货币基金 `data: []`；不存在的代码返回 nginx 404 HTML |
| TX-04 | TENCENT | ABSENT | — | — | — | 无 | 无（`em_directory` 是全量名录，不是按词搜索） | `v_hint="jj~code~name~拼音~KJ^..."`，记录用 `^`、字段用 `~`，名称是 `\uXXXX` 转义；前缀混 `jj`/`sz`/`sh`，同一基金可能以 `sz`（场内）出现 |
| TX-05 | TENCENT | ABSENT | — | — | — | 无 | `tx_index_kline`（同域 web.ifzq.gtimg.cn，不同 app，数据无关） | **上游已下线**：`{"code":21,"msg":"interface offline","data":[]}`；项目 `gate.py`:533 也已按"估值不可用"处理 |
| DJ-01 | XUEQIU_DANJUAN | ABSENT | — | — | — | 无（`dj_detail` 仅在 field_policy.yaml:13 预留） | 与 `em_jbgk`/`em_pzd` 档案字段重叠（不同上游） | 000198 返回 `result_code=600001`、`data=null`（货基或未收录），必须按 result_code 判失败；`keeper_name` 是托管人、基金公司在 DJ-02；无单位净值 |
| DJ-02 | XUEQIU_DANJUAN | ABSENT | — | — | — | 无（`dj_profile` 预留于 field_policy.yaml:19-25） | `em_pzd` 的 `Data_assetAllocation` 是同类资产配置事实 | `fund_position` 是资产配置比例，不是持仓明细；费率字段含申购/赎回分档，与 `fund_fee_tier`(0006:3) 结构不同 |
| DJ-03 | XUEQIU_DANJUAN | ALREADY_PRESENT | `dj_nav`（source_registry.yaml:79-89，url:82，domain=validation） | `check_sample` fundana/validate/cross.py:254（`fetcher.get`:270，循环:267） | `_parse_dj` cross.py:201 | **仅** `nav_cross_check`（0011_batch_a_trust.sql:2，写入 cross.py:55） | 与 `em_lsjz` 互为降级（cross.py:267 顺序 dj_nav→em_lsjz）；不写 `fund_nav_daily` | 只取 `date` / `nav` / `unit_nav` / `value` 与 `percentage` / `daily_growth`；`value` 是累计净值，`_parse_dj`:216 在 nav 缺失时回退用它当单位净值（错配风险）；只服务抽样校验，不是净值主源 |
| DJ-04 | XUEQIU_DANJUAN | ABSENT | — | — | — | 无 | 无 | `fund_nav_growth` 是**复权收益曲线**（`nav`+`percentage`），与单位净值不同口径，不能写 `fund_nav_daily`；`day=ty` 只给近一年 |
| DJ-05 | XUEQIU_DANJUAN | ABSENT | — | — | — | 无 | `em_pzd` 的 `Data_performanceEvaluation`（同类，结构不同） | 阶段/年度业绩含 `standard_index_nav`，是相对基准的业绩，不是净值 |
| DJ-06 | XUEQIU_DANJUAN | ABSENT | — | — | — | 无 | `em_pzd` 的 `Data_assetAllocation`（同事实、不同上游） | 单日快照比例（stock/cash/bond/other），无历史；与 `src_zqcc_holding`(0001:163) 的债券明细不是一回事 |
| DJ-07 | XUEQIU_DANJUAN | ABSENT | — | — | — | 无 | `em_jjjl`/`src_manager_history`(0001:175) 的经理任职（不同上游） | `post_date` 是任职日、`cp_term` 是任职天数；`performance_year` 是该经理任期年化，不是基金收益 |
| DJ-08 | XUEQIU_DANJUAN | ABSENT | — | — | — | 无（全库无交易日历表） | 无 | 只有申购/赎回确认日与查询日，是**交易规则**不是净值；不能当日历表用于净值对齐 |
| DJ-09 | XUEQIU_DANJUAN | ABSENT | — | — | — | 无 | 与 DJ-03/DJ-04 同源（净值+区间收益） | `unit_nav`/`unit_acc_nav` 与 `nav_grtd`/`nav_grl1w…nav_grl5y` 混在一个响应里：前者是净值，后者是区间收益率，必须分开落库 |
| EID-01 | CSRC_EID | PARTIAL | `csrc_lifecycle`（source_registry.yaml:167-177，url:170） | `collect` fundana/lifecycle_csrc.py:140（`fetcher.get`:154） | `parse_csrc_lifecycle` parsers.py:809 | `fund_lifecycle`（0026_pit_lifecycle.sql:45） | `csrc_lifecycle` 是同域**公告目录**接口（advanced_search_report.do），不含净值；`csrc_lifecycle_pdf`:178-188 是 PDF 下载 | 该接口虽 `content-type: text/html` 实为 JSON；`shareNetValue` 是官方披露净值，**有滞后**（wide_window 最新 2026-12-04，同时点东财已到 12-07）；分页参数语义未明（start=10 返回 0 条） |
| THS-01 | THS | ABSENT | — | — | — | 无 | 无（`em_nav_snapshot` 是同日批量净值，不同上游） | 单次响应 6.2 MB（gpx 6002 KB、zqx 6208 KB），需分页/流式；jsonp 包 `g(...)`；`net`=单位净值、`totalnet`=累计净值、`newdate`=净值日、`rate`/`syrate`=日增长率(%)、`ranges`=净值变动额、`net1`=前一日净值；`{category}_rate_desc_{date}` 里 date=0 表示"最新" |
| SN-01 | SINA | ABSENT | — | — | — | 无（`market_index_daily` 0018:4 只存指数收盘，无 ETF/LOF 价格） | 无 | **场内成交价**，不是净值：`trade`=最新价、`settlement`=昨收、`buy`/`sell`=买一/卖一；开盘前（09:15）`trade` 全 0；分页每页 100 条 |
| SN-02 | SINA | ABSENT | — | — | — | 无 | 无 | 返回 `var KLC_K2_sh510300="K2/..."` 加密串，非明文 JSON；即拿即用不可行 |
| EM-01 | EASTMONEY | ALREADY_PRESENT | `em_pzd`（source_registry.yaml:36-46，url:39） | `collect_pzd_one` fundana/collect.py:276（`fetcher.get`:280） | `parse_pzd` parsers.py:192 + `pzd_nav_rows` parsers.py:219 | `fund_nav_daily`（0001_init.sql:286，写入 collect.py:326-331，`nav_source="em_pzd"`:325）；`src_pzd_profile`（0001:125，upsert 296-306） | 无（本 endpoint 即主净值源；cross.py:293 以 `em_pzd` 为 source_a） | 4 位小数精度，与 `em_b1` 的 6 位差 1e-5 量级（collect.py:614-619 用 1e-4/0.02 阈值过滤，避免误判修订）；`growth_pct` 取 `equityReturn`；货币基金无 `Data_netWorthTrend` → `provider_null`（collect.py:287） |
| EM-02 | EASTMONEY | PARTIAL | `em_lsjz`（source_registry.yaml:90-100，url:93） | `check_sample` cross.py:254（`fetcher.get`:270） | `_parse_lsjz` cross.py:230 | `nav_cross_check`（0011:2） | 同一份 `LSJZList` 数据的**另一个入口**：本 endpoint `fundf10.eastmoney.com/F10DataApi.aspx?type=lsjz`，项目用的是 `api.fund.eastmoney.com/f10/lsjz` | 本 endpoint 实测**空载荷**：6 组参数变体全部只返回 `var apidata=`（12 字节）；可用入口（EM-02b）返回 `jQuery1({Data:{LSJZList:[...]}})`，字段 `FSRQ/DWJZ/LJJZ/JZZZL`；`_parse_lsjz` 丢弃 `LJJZ`（累计净值）与 `SGZT/SHZT` |
| EM-03 | EASTMONEY | ABSENT | — | — | — | 无（全库无估值表；migrations 里 valuation/gsz 零命中） | 无（`em_nav_snapshot`:47-56 是正式净值快照，不可替代） | **估算净值**，不是正式净值；`totalCount` 31960，但 `GSZ` 覆盖不全（8 只样本仅 4 只有值，110022 为 null）；`GZTIME` 停在 `15:00`；备用域 `fundcomapi.eastmoney.com` 与 `fundcomapi.tiantianfunds.com` 均可用 |

## 2. 字段映射（外部字段 → 本项目字段）

| endpoint | 外部字段 | 本项目字段 | 说明 |
| --- | --- | --- | --- |
| EM-01 | `Data_netWorthTrend[].y` | `fund_nav_daily.unit_nav` | parsers.py:236 |
| EM-01 | `Data_netWorthTrend[].equityReturn` | `fund_nav_daily.growth_pct` | parsers.py:238，百分点 |
| EM-01 | `Data_netWorthTrend[].x`（毫秒） | `fund_nav_daily.nav_date` | parsers.py:231 + `_ms_to_date`:251，固定 +08:00（parsers.py:248 注释：用 UTC 解释曾致 901 万行错位） |
| EM-01 | `Data_ACWorthTrend[].y` | `fund_nav_daily.acc_nav` | parsers.py:199-200 / 237 |
| EM-01 | `syl_1n` / `fund_Rate` / `fund_sourceRate` / `fund_minsg` | `src_pzd_profile.syl_1n_pct` / `rate_pct` / `source_rate_pct` / `minsg` | parsers.py:205-208 |
| EM-01 | `Data_currentFundManager` / `Data_fluctuationScale` / `Data_assetAllocation` / `Data_holderStructure` / `Data_performanceEvaluation` | `src_pzd_profile.manager_json` / `scale_json` / `asset_alloc_json` / `holder_json` / `performance_json` | parsers.py:210-215；原样存 JSON |
| EM-01 | `fS_name` | 无 | parsers.py:202 解析出 `name`，collect 未落库 |
| EM-02 / em_lsjz | `FSRQ` | `nav_date` | cross.py:241 |
| EM-02 / em_lsjz | `DWJZ` | `unit_nav` | cross.py:246 |
| EM-02 / em_lsjz | `JZZZL` | `growth_pct` | cross.py:245-246，百分点 |
| EM-02 / em_lsjz | `LJJZ`、`SGZT`、`SHZT` | 无 | 解析器未取 |
| DJ-03 | `date` | `nav_date` | cross.py:208 |
| DJ-03 | `unit_nav` → `nav` → `value`（三级回退） | `unit_nav` | cross.py:212-216；`value` 实为累计净值，回退有错配风险 |
| DJ-03 | `daily_growth` → `percentage` | `growth_pct` | cross.py:217-219 |
| DJ-03 | `value`（累计净值） | 无（未映射 `acc_nav`） | 校验只用单位净值+日增长 |
| EID-01 | `shareNetValue` | 无（可对应 `fund_nav_daily.unit_nav`） | 官方披露净值，滞后 |
| EID-01 | `totalNetValue` | 无（可对应 `acc_nav`） | |
| EID-01 | `valuationDate` | 无（可对应 `nav_date`） | |
| EID-01 | `gainPer` / `gainPerBai` | 无（可对应 `growth_pct`） | 单位未验证 |
| EID-01 | `code` / `shortName` / `reportSendDate` | `fund_lifecycle` 里同名字段（不同接口） | parse_csrc_lifecycle parsers.py:809 只取 6 位代码 + `reportSendDate` |
| TX-01 | 第 6 字段 | `unit_nav` | 例 `3.0980` |
| TX-01 | 第 7 字段 | `acc_nav` | 例 000001 = 3.5960 |
| TX-01 | 第 8 字段 | `growth_pct` | 例 `2.9236` = +2.92% |
| TX-01 | 第 9 字段 | `nav_date` | `2026-12-07` |
| TX-01 | 第 2 字段（GBK） | `fund.name`（候选） | 需按 GBK 解码，`_decode` http.py:282 |
| TX-01 | 第 3/4 字段（`0.0000`） | 无 | 疑似原估值/估算涨幅，已停更 |
| TX-03 | `data[][0]` / `[1]` / `[2]` | `nav_date` / `unit_nav` / `acc_nav` | 三列，无日增长率 |
| TX-04 | `v_hint` 记录第 2/3 字段 | `fcode` / `fund.name`（候选） | 名称需 `\uXXXX` 反转义；第 1 字段 `jj/sz/sh`、第 4 字段拼音无对应列 |
| THS-01 | `net` / `totalnet` / `newdate` | `unit_nav` / `acc_nav` / `nav_date` | 键为 6 位代码 |
| THS-01 | `rate` / `syrate` | `growth_pct` | 百分点 |
| THS-01 | `ranges` / `net1` / `totalnet1` | 无 | 净值变动额、前一日净值，无对应列 |
| SN-01 | `trade` / `settlement` / `changepercent` / `volume` / `amount` / `ticktime` | 无 | 场内价格类字段，全库无对应表 |
| SN-02 | KLC 加密串 | 无 | 需先解码 |
| DJ-01 | `fd_code` / `fd_name` / `found_date` | `fund.fcode` / `fund.name` / `fund.estab_date`（候选） | |
| DJ-01 | `keeper_name` | `src_jbgk_profile.custodian`（候选） | 是托管人，不是基金公司 |
| DJ-01 | `totshare` / `fund_rates` | `src_jbgk_profile.share_scale` / `fund_fee_meta`（候选） | |
| DJ-01 | `manager_name` / `growth_day` | 无 | |
| DJ-02 | `fund_company` / `fund_position` | `fund.company_name` / `src_pzd_profile.asset_alloc_json`（候选） | |
| DJ-06 | `stock_percent` / `cash_percent` / `bond_percent` / `other_percent` | `src_pzd_profile.asset_alloc_json`（等价事实） | |
| DJ-07 | `name` / `post_date` / `cp_term` | `src_manager_history.mgr_name` / `start_date` / `days`（候选） | |
| DJ-09 | `unit_nav` / `unit_acc_nav` / `end_date` | `unit_nav` / `acc_nav` / `nav_date`（候选） | |
| DJ-09 | `nav_grtd` / `nav_grl1w…nav_grl5y` / `nav_grbase` | 无 | 区间收益率，与净值必须分开 |
| DJ-04 / DJ-05 / DJ-08 / TX-05 | — | 无 | 收益曲线 / 业绩评价 / 交易规则 / 已下线 |

## 3. 现有取数链路摘要

```
config/source_registry.yaml (18 源，url/parser/ttl/rate_qps)
  → config.py SourceSpec:16-26，load:92-108（parser 缺省 = source_id）
  → Fetcher(cfg, conn, run_id)            fundana/daily.py:87
      get(source_id, key, force)          fundana/fetch/http.py:100
        build_url                          http.py:72
        is_fresh（缓存命中）                http.py:84 / 106-112
        RateLimiter.wait（rate_qps）        http.py:39 / 46
        重试                                http.py:121
        5xx / >=400 / 空响应判定            http.py:129 / 140 / 155
        put_raw + log_fetch                http.py:163（db.py:157 / 182）
      → FetchResult(text, raw_sha256, from_cache, business_ok)  http.py:25
  → collect_*（collect.py）→ parsers.parse_*（parsers.py）
  → conn.execute INSERT/UPDATE（fund_nav_daily 等）→ commit
  → daily.py 阶段编排 → publish
```

- 解析器注册：`cli.py`:43-54 `parsers_map`；`cli.py`:40-42 `samples`；`cli.py`:126 `_probe_dj_nav`。
- 业务失败语义：`mark_business_failure` http.py:269；`collect_pzd_one` 把 `ParseError` 分 `provider_null` / `parse_failed`（collect.py:287-289）。
- 净值主路径：`collect_pzd_one` collect.py:276 → `pzd_nav_rows`:290 → 读旧值 :308-311 → 修订判定 :314-325 → `fund_nav_daily` :326-331（`nav_source="em_pzd"`）。
- 当日快照路径：`collect_nav_snapshot` collect.py:577 → `fetcher.get`:584 → `parse_nav_snapshot`:588（列定义 parsers.py:270，解析:278）→ 精度/修订判定 :614-619 → `nav_source="em_b1"`:625（INSERT :626-635）→ 前一日 `nav_source="em_b1_prev"`:651（INSERT :652-660）→ `fund_buyable_daily`:662-674。
- 净值缺口回补：`missing_nav_dates`:684、`_backfill_candidates`:720、`backfill_nav_gaps`:747。
- 跨源校验：`daily.py`:192 → `cross.check_daily` validate/cross.py:86 → `check_sample`:254（`dj_nav`→`em_lsjz` 降级 :267-278，本地取数 :283-285，比较 :291/:299）→ `nav_cross_check`（`_persist` cross.py:55）。
- 指数/因子：`collect_index` collect.py:120（`em_index_kline`/`tx_index_kline`/`cb_new_composite`），解析 `parse_index_kline` parsers.py:729、`parse_tx_index_kline` parsers.py:764、`parse_chinabond_index` parsers.py:688 → `market_index_daily`（0018:4）。
- 生命周期：`lifecycle_csrc.collect` :140 → `parse_csrc_lifecycle` parsers.py:809 → `fund_lifecycle`（0026:45）。

`daily.py` 阶段顺序（`run` :59，`main` :473）：

| # | stage | 行号 | 说明 |
| --- | --- | --- | --- |
| 1 | watchdog | 82 | 回收僵尸 run（`ops_health.reap`） |
| 2 | directory | 91 | `collect_directory` 50，失败即 failed |
| 3 | status | 98 | `collect_status` 78，失败即 failed |
| 4 | index | 108 | `collect_index` 120，失败不阻断 |
| 5 | snapshot | 117 | `collect_nav_snapshot` 577，失败即 failed |
| 6 | nav_backfill | 132 | `backfill_nav_gaps` 747，失败不阻断 |
| 7 | nav_gap_queue | 160 | 缺口队列（`missing_nav_dates` 684） |
| 8 | cross_check | 192 | `cross.check_daily` 86（dj_nav/em_lsjz） |
| 9 | metrics | 219 | 指标 |
| 10 | comparability | 235 | 可比性 |
| 11 | factors | 251 | 因子暴露 |
| 12 | mrar | 264 | |
| 13 | fuse | 285 | 可投性融合 |
| 14 | freeze | 311 | 冻结候选 |
| 15 | screen | 315 | 筛选 |
| 16 | publish_precheck | 339 | |
| 17 | publish | 370 | |
| 18 | publish_verify | 380 | |
| 19 | maintenance | 402 | `maintenance.run`（TASKS 定义 26-32） |
| 20 | lifecycle | 414 | `_maybe_collect_lifecycle` 33 |
| 21 | forward | 423 | |
| 22 | shadow_rank | 438 | |
| 23 | shadow_forward | 453 | |
| 24 | db_optimize | 466 | |

> 顺序按文件中追加顺序排列（freeze 311 在 screen 315 之前），不是按功能分组。

## 4. 缺口清单

### 4.1 四项重点

**① 盘中估值（EM-03、TX-05）—— 全缺，且上游半死**

- 无表：`migrations` 中 `gsz/gzzl/valuat/estimat` 零命中。
- 无代码：`fundana` 中仅两处命中，且都不是实现——`parsers.py`:214（`Data_performanceEvaluation` 误匹配）、`publish/gate.py`:533。
- 门禁已认输：`gate.py`:532-535 把 `valuation_unavailable` 固定写 `warn`，note 明确写"fundgz 已下线"，不阻断发布。
- 前端有同名但无关：`web/app.js`:2522-2526 的 `rank_estimate` 是**榜单名次估算**，`api/decision.py`:362-377 生成，不是净值估值。
- 上游现状：TX-05 `code=21 interface offline`；EM-03 可用但 `GSZ` 覆盖不全（8 只样本 4 只有值，110022 无值），`GZTIME` 固定 `15:00`。

**② 官方披露净值（EID-01）—— 全缺**

- `csrc_lifecycle` 打的是同域**公告目录** `advanced_search_report.do`（registry:170），落 `fund_lifecycle`（0026:45），只有代码/短名/报告名/披露日/上传 ID，**没有净值**。
- `parse_csrc_lifecycle` parsers.py:809 明确只保留 6 位代码 + `reportSendDate`。
- EID-01 是官方 `shareNetValue/totalNetValue/valuationDate`，但滞后（样本最新 2026-12-04 vs 东财 12-07）。

**③ 基金搜索（TX-04）—— 全缺外部源**

- 只有本地库检索：`api/insights.py`:54（SQL LIKE）、`api/server.py`:22 路由 / :302 handler / :1090 `_search`。
- 名录源 `em_directory`（registry:4-13）是**全量下载**，不是按关键词/拼音搜索。
- `labels.py` SOURCE_LABELS:8-21 仅 12 个源，无腾讯/同花顺/新浪/估值。

**④ 场内行情（SN-01、SN-02）—— 全缺**

- 无价格表：`market_index_daily`（0018:4）只存指数收盘价（`index_code/trade_date/close/pct_chg`），不含 ETF/LOF 二级市场价格。
- `fund_nav_daily` 是**净值**，与场内成交价是两个口径，不能互相替代（折溢价即二者之差）。
- SN-02 返回加密串 `KLC_K2_*`，库内无解码实现。

### 4.2 其余缺失（按 provider）

| provider | 缺的 endpoint | 影响 |
| --- | --- | --- |
| TENCENT | TX-01、TX-02、TX-03、TX-04 | 少一条独立净值源（TX-03 含累计净值，可作第三源交叉验证） |
| XUEQIU_DANJUAN | DJ-01、DJ-02、DJ-04、DJ-05、DJ-06、DJ-07、DJ-08、DJ-09 | 蛋卷只用来做净值校验，档案/业绩/资产配置/经理/交易规则全部空缺；`field_policy` 的 `dj_detail`/`dj_profile` 是空头支票 |
| CSRC_EID | EID-01 | 无官方净值口径，全部依赖商业上游 |
| THS | THS-01 | 少一条"按分类+按日期"批量净值源（单次可拿 7000+ 只） |
| SINA | SN-01、SN-02 | 无场内价格/成交，折溢价、场内流动性类指标无法做 |

### 4.3 结构性缺口

- `fund_nav_daily.nav_source` 注释（0001:292）写 `em_pzd|dj_nav|em_lsjz`，实际写入值只有 `em_pzd`(collect.py:325)、`em_b1`(625)、`em_b1_prev`(651)；`dj_nav`/`em_lsjz` 从不写入本表，只在 `nav_cross_check` 出现。注释与实现不一致。
- `data_health.py`:107 的 `SOURCE_ALIASES` 把 `em_b1`/`em_b1_prev` 归并到 `em_nav_snapshot`，说明"源 ID"与"nav_source 值"是两套命名，新增源时容易漏。
- 无交易日历表（DJ-08 无处落），净值对齐靠 `business_date` 约定。

## 5. 无法确定的点

1. **EM-02 为何空载荷**：`fundf10.eastmoney.com/F10DataApi.aspx?type=lsjz` 在 6 组参数（含无日期、per=20、sdate only、rt 缓存）下全部只返回 `var apidata=`（12 字节）。是接口废弃、还是需要 Referer/Cookie/签名参数，源码与响应都看不出来；对照入口（`api.fund.eastmoney.com/f10/lsjz`）正常返回 `LSJZList`。
2. **TX-05 是永久下线还是临时**：`code=21 / interface offline` 只说明当前不可用；无公告可查。
3. **EM-03 的 `GSZ` 覆盖规则**：哪些基金有估值、为何 110022 这类主动权益为 null，只能实测统计，源码无依据。`GZTIME=15:00` 是否为收盘估值时间戳也需确认。
4. **DJ-03 的分页上限**：registry url 带 `size=1000`，探针只验了 `size=10`（返回 10 条）。`size=1000` 是否被接受、单页上限多少未知——直接决定 `check_sample`（`days=250`，cross.py:254）实际能比对多少天。
5. **DJ-01 的 `result_code=600001` 语义**：000198 返回 `data=null`，是"货基不支持"还是"未收录"未知，需再打几只货基/ETF 验证。
6. **EID-01 分页语义**：`start=0` 返回 10 条、`start=10` 返回 0 条（`iTotalRecords=0`），说明 `start` 可能不是偏移而是页号；且宽窗口能取 25 条，说明日期参数另有含义。需要抓包/多组参数实测。
7. **官方披露净值的口径与滞后**：`shareNetValue` 是否含分红再投、披露 T+N 具体几天、与东财 `DWJZ` 是否严格一致，需拿同一批基金逐日比对。
8. **SN-02 的 `KLC_K2_*` 编码**：加密串结构未知，库内无解码器，是否值得解也未知（SN-01 已能拿实时行情，SN-02 只多历史成交）。
9. **THS-01 的 6.2 MB 响应**：探针在 64 KiB 处截断（`base_*` 均为 65536 字节），完整响应靠 `full_*` 重抓。是否有更小的分类/分页入口、能否只取变更部分，未验证。
10. **TX-03 的早期周频边界**：110022 从 20100827 起按周披露、近年才日频，切换点在哪一年、是否所有基金一致，需逐只统计；直接把 TX-03 当连续日频会污染收益计算。
11. **货币基金覆盖**：TX-01 对 000198 返回全 0 且日期为空，TX-03 返回 `data: []`，EM-01 无 `Data_netWorthTrend`。货基（万份收益/七日年化）在本项目的净值模型里如何表达，源码中无对应表或字段。
12. **source_registry 的 18 vs 19**：任务描述与文件实际条数差 1，已按文件为准；若上游另有清单，需对齐是哪一条被漏数。

## 附：证据索引（探针与响应样本）

| endpoint | probe.py 行 | evidence 目录 | 关键观察 |
| --- | --- | --- | --- |
| TX-01 | 152 | `evidence/TX-01/` | GBK 文本，`~" 分隔 10 字段 |
| TX-02 | 153 | `evidence/TX-02/` | 多行同构，缺代码 → `v_pv_none_match` |
| TX-03 | 156 / 214 / 316 | `evidence/TX-03/` | 3929 行（110022），三列含累计净值；000198 空；999999 为 404 HTML |
| TX-04 | 160 | `evidence/TX-04/` | `^` 分记录，`\uXXXX` 名称 |
| TX-05 | 225 | `evidence/TX-05/` | `code:21 interface offline` |
| DJ-01 | 165 | `evidence/DJ-01/` | 000198 `result_code=600001` |
| DJ-02 | 166 | `evidence/DJ-02/` | `fund_company/fund_position/manager_list` |
| DJ-03 | 168 | `evidence/DJ-03/` | 每页 10 条；`value` 为累计净值 |
| DJ-04 | 171 | `evidence/DJ-04/` | `fund_nav_growth` 复权曲线 |
| DJ-05 | 172 | `evidence/DJ-05/` | `annual_performance_list`/`stage_performance_list` |
| DJ-06 | 173 | `evidence/DJ-06/` | `stock_percent 90.45` 等 |
| DJ-07 | 175 | `evidence/DJ-07/` | `post_date/cp_term/performance_year` |
| DJ-08 | 178 | `evidence/DJ-08/` | `buy_query_date/sale_confirm_date` |
| DJ-09 | 180 | `evidence/DJ-09/` | 净值 + `nav_grl1w…5y` 混排 |
| EID-01 | 182-184 / 313 | `evidence/EID-01/` | JSON 伪装 HTML；`iTotalRecords` 分页；wide_window 25 条 |
| THS-01 | 187 / 218 / 320 | `evidence/THS-01/` | `full_*` 6.0-6.2 MB；`info.count` 7414 |
| SN-01 | 191 | `evidence/SN-01/` | 100 条/页；09:15 `trade` 全 0 |
| SN-02 | 193 | `evidence/SN-02/` | `KLC_K2_*` 加密串 |
| EM-01 | 197 | `evidence/EM-01/` | full 110022 571 KB / 3940 个净值点 |
| EM-02 | 201 / 289-301 | `evidence/EM-02/`、`EM-02b/` | 本接口 12 字节空载荷；EM-02b 正常 |
| EM-03 | 205-207 / 228-232 | `evidence/EM-03/`、`EM-03b/` | `totalCount 31960`；`GSZ` 部分 null |
