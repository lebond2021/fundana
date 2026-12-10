# Stage 6 多数据源验证报告（stage6_source_validation）

生成时点：2026-12-09（北京时间，Stage 6.1 修订版）
范围：隔离研究。**未修改生产配置、未向生产库写入任何新供应商数据、未部署任何新代码**。
结构化同源数据：`stage6_source_test_results.json`（本文件所有数字均取自该 JSON 或其中引用的原始产物，不再手工另算一套）。

## 0. 结论摘要

| 维度 | 结论 |
|---|---|
| 可作正式净值备用 | TX-01（腾讯最新净值）：同供应商不同接口，**独立获取渠道，非独立上游** |
| 可作历史回补 | TX-03（腾讯按年历史）：覆盖 2013-07-22 起，单只一次请求，用于真实历史缺口 |
| 可作争议裁判 | EID-01（证监会官方披露）：**仅 HTTP、无披露时刻字段**，永久 ARBITER_ONLY，不覆盖 canonical |
| 已在生产 | DJ-03（蛋卷）：只取第一页的缺陷确认，需分页；5 只后端份额中仅 1 只有真实数据 |
| 独立性现状 | 生产 `pair_kind` 的 cross_source 里混着同供应商对（em_pzd vs em_lsjz），已按五级分类改造 |
| 覆盖率（影子，12-08） | exact_date 91.18% / expected_disclosure 97.45% / usable_nav 97.27% / overdue 2.44% |
| 缺口队列 | 2,087 条未解决（生产副本迁移后）；0051 重分类后 **not_expected 1,362 / not_due 510 / due 215**（§11.3）；旧排序 200 配额下 = missing 200 / historical 0 / never 0（饥饿），新配额 6 轮共消费 215 条 = 110/57/48 |
| 日期语义 | 数值命中另一日期**只能判 suspected**（3,095 行快照值在库内命中 ≥2 个日期，实例最多 9 个） |
| 当日增量 | 三源对 12-08 当日缺口的增量均为 0；唯一真实增量是 1 只后端份额（+0.01pp） |
| TX-01 容灾实测（§11.6） | screening 200/200 同日同值、mismatch 0、9 请求 0 失败、p50 142ms；**同日缺口可补 0**（missing 60/60 值早于当日、never_nav 40/40 无行） |
| TX-03 缺口回补实测（§11.6） | 18 只 / 46 个真实缺口日 **可补 0**；缺口日腾讯同样无净值 → 属未披露而非渠道缺失（样本小，不外推） |

## 1. 接口实测

| 源 | 端点 | 体积/延迟 | 关键事实 |
|---|---|---|---|
| TX-01/TX-02 | `https://qt.gtimg.cn/?q=jj<code>,...` | 单只 85–90B，40 只批量约 3.5KB，340–600ms | GBK；字段位 5=单位净值 6=累计 7=增长率 8=日期；单行日期为空或净值≤0 只跳过该行 |
| TX-03 | `https://stockjs.finance.qq.com/fundUnitNavAll/data/year_all/<code>.js` | 112–133KB/只，520–650ms | 历史自 2013-07-22 起（000245 2,127 行），**不是"最近 2000 根"**；无增长率、未复权 |
| DJ-03 | `https://danjuanapp.com/djapi/fund/nav/history/<code>?page=1&size=1000` | 74KB/1000 行，约 700ms | items 倒序；默认 size=20；**page 越界时 total_items 返回 0**，不能用第 2 页反推总页数 |
| EID-01 | `http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do` | 10–16KB，150–360ms | 每个估值日两行（空壳+有值）；`uploadDate`/`importDatetime` 实测为空 → **拿不到披露时刻**；`https` 实测 TLS 握手失败（curl 000） |

EID 传输安全结论：只有 HTTP 且无完整性保障 → 按 m07700 §七，**不得自动覆盖正式净值**，永久限于裁判与抽样用途。

## 2. 供应商独立性（五级）

`fund/fundana/validate/cross.py` 新增常量与函数：

- 级别：`same_vendor` < `different_vendor_unverified` < `independent_channel` < `verified_independent_upstream`；无法判定为 `unknown_lineage`。
- `independence_of(source_a, source_b)` / `independence_evidence(source_id)`：按 `config/source_registry.yaml` 的 vendor 归属与 `upstream` 声明判定，**不把"不同 vendor"直接当作独立**。
- `pair_kind_of` 改为按独立性等级派生：只有达到 `independent_channel` 及以上才算 `cross_source`；同 vendor 或不同 vendor 未验证 → `same_source` / `vendor_unverified`。
- `CROSS_SOURCE_MIN_RANK = INDEPENDENT_CHANNEL`；生产 `require_cross_source` **保持原值不变**。

实测后果（历史数据的口径修正）：12-08 的 17,062 行里，原口径计入 cross_source 的 `em_pzd vs em_lsjz` 对，两者同属东方财富 → 现归 `same_source`。即"跨源可比 24 行、0 不一致"这类历史表述，在五级口径下不再成立为独立证据。

各源定性：

| 源 | vendor | 级别 | 说明 |
|---|---|---|---|
| em_pzd / em_lsjz / em_b1 / em_b1_prev | eastmoney | same_vendor | 同上游不同接口，互相不能作独立证据 |
| tx_jj / tx_year_all | tencent | independent_channel | 与东财不同供应商，但上游未验证 |
| dj_nav | danjuan | different_vendor_unverified | 与东财不同，但上游与字段语义未取得第三方证明 |
| eid_fund | csrc | official_channel（单列） | 官方披露渠道，不作商业源独立性证明 |

## 3. 日期语义八问（m07700 §三 / §九）

证据来自生产 12-08 快照 30,099 行与 `fund_nav_daily` 的逐值匹配（只读查询）：

| 问题 | 结论 | 证据 |
|---|---|---|
| ①不同日期同值是否被 pass 吞 | 是，且**无法区分** | 快照值在库内命中 1 个日期 5,276 行、2 个 1,952 行、3 个 580 行、≥4 个 463 行、0 个 20,216 行、无值 1,612 行 |
| ②连续多日完全同值 | 常见 | 000074 的 1.8940 连续命中 9 个交易日；000077/000112 各 7 个 |
| ③单日命中 vs 多日同时命中 | 单日命中 5,276、多日命中 3,095 | 数值命中不具唯一性 → 只能 suspected |
| ④供应商日期滞后但值已更新 | 存在（即 12-08 事故形态） | 3,133 行 date_a=12-04 而 value 等于 12-07 净值 |
| ⑤同日期真冲突 | 12-09 批次 mismatch 0 | 见 validation_batch `daily-b03e4513f241c4ae` |
| ⑥日期缺失 | 345 行 missing（快照无日期） | 同批次 by_date_class |
| ⑦统计分母 | 分母 = 本轮 `unit_nav` 行（8,703），非全部字段行 | `summarize` 的 nav_rows；nav_date 派生行不再重复计入 |
| ⑧是否都受质控 | 四类全进 `date_ratio` 分子，另给分项比率 | 新增 `date_class_ratio`（confirmed/suspected/stale/undetermined 各自 / nav_rows） |

分类规则（当前代码）：

- `date_shift_confirmed` 只有一个入口——`_third_party_confirms()`：库内存在**非东财系**来源的同日同值记录。生产库当前只有东财系 → 恒为 False。
- 数值精确命中另一交易日 → `date_shift_suspected`（含唯一命中）。**m07700 §九 之前把唯一命中判 confirmed 是过度断言，已改回 suspected。**
- 上游自报日期（`raw_sha256` 解出的原始响应日期）与库内日期不一致时走 `date_class=stale`/raw 路径，属"可靠日期字段"证据。
- 未命中任何日期且快照日早于库内最新 → `stale`；其余 → `undetermined`。

### 3.1 EID 裁判抽样实测（官方披露渠道，2026-12-09 10:20–10:45）

抽样对象是生产批次 `daily-b03e4513f241c4ae`：pass 20 / date_shift 20 / undetermined 8 / missing 6（54 只，6 秒间隔，原始响应存 `eid_evidence/`、`eid_evidence_shift/`）。**EID 有两个通道，必须分开记账**：

| 通道 | 含义 | 第一轮 54 只证据文件 |
|---|---|---|
| 带净值 | `aaData[].shareNetValue` 非空，`valuationDate` 是正式净值所属日 | 28 个文件 / 721 条记录中 344 条带值 |
| 只有披露日期 | 有 `valuationDate` 但 `shareNetValue`/`totalNetValue` 全空 | 23 个文件 |
| 窗口内无记录 | 该代码在窗口内没有披露行 | 3 个文件 |

结论（按组）：

| 组 | n | EID 同日同值 | EID 只有日期 | 无记录 | 判读 |
|---|---|---|---|---|---|
| pass | 20 | **20**（0.908 / 0.882 / 1.0279 / 2.1274… 逐位一致） | 0 | 0 | 官方渠道独立确认"同日一致"成立 |
| undetermined | 8 | **6**（159110–159116 一类 101.6093…） | 0 | 2 | 本地缺第二源的行，官方有值可补证 |
| missing | 6 | 0 | 0 | 6 | 官方窗口内也无披露 → 旁证"未披露"，不是渠道缺失 |
| date_shift | 20 | 0 | 9 | 11 | 见下 |

date_shift 20 条按各自 `date_a±10 天` 重开窗（首轮固定窗口 11-20..12-09 对 3 月/9 月的 date_a 全落窗外，属窗口设置错误，已纠正）：

- **9 条** EID 有该日披露行但无净值 → 只能证明"该日披露过"，数值不可证（`eid_date_only`）。
- **10 条** EID 窗口内有披露记录但没有 `date_a` 这一天 → 该日很可能不是真实披露日。
- **1 条**（001785）`shareNetValue` 恒为 `0.0000`（货基形态字段），按"无值"处理，不能当 0 参与比较。

**date_a 本身不可信的直接证据**：20 条里 **9 条 `date_a` 是周六/周日**（001046 2026-09-27 周日、003868/004832 2026-03-08 周日、005649 2026-03-01 周日、005858/008464 2026-04-26 周日、005863 2026-10-11 周日、006108 2026-06-27 周六、006394 2026-09-12 周六）。非交易日不可能有正式净值 → 这是**快照 MM-DD 字段不可用**，不是日期错位。

据此本轮改了两处代码（工作树，未部署）：

1. `cross.check_daily` 新增非交易日前置判定：`date_a` 非交易日且非货币基金 → `status=undetermined / basis=non_trading_snapshot_date / reason=snapshot_date_not_trading`，不再走同日比较与 alt 命中（`fund/fundana/validate/cross.py`，用 `fund/fundana/cn_calendar.py:is_trading_day`）。
2. `alt_hits` 加 ±10 天窗口（`ALT_WINDOW_DAYS`），跨年同月同日同值不再算命中。

因此生产 `date_shift_confirmed` 仍恒为 0：`_third_party_confirms()` 只读库内非东财系同日同值，EID 证据没有落库通道。**把 EID 抽样证据接成 confirmed 依据需要新增证据表与迁移，属部署后事项，本轮不做**（避免用抽样证据覆盖全市场结论）。

### 3.2 EID 独立抽样扩到 200（m07700 §六 的样本量要求）

样本：`eid_sample200.json`，分层 screening 120 / missing_on_as_of 30 / never_nav 20 / historical_gap 20 / new_fund 10（去重后 **199 只**，请求 200 次），业务日 2026-12-08、窗口 ±10 天、间隔 6s，耗时 1,219.1s，0 错误。结果：`eid_independent_sample_result.json`。

| 分层 | n | 带值通道 | 可比 | 一致 | 冲突 | 只有日期 | 无记录 |
|---|---|---|---|---|---|---|---|
| screening | 120 | 120 | 120 | **120** | 0 | 0 | 0 |
| new_fund | 10 | 7 | 7 | **7** | 0 | 1 | 2 |
| missing_on_as_of | 30 | 0 | 0 | — | — | 1 | 29 |
| never_nav | 20 | 0 | 0 | — | — | 4 | 16 |
| historical_gap | 20 | 0 | 0 | — | — | 0 | 20 |
| **合计** | 200 | 127 | 127 | **127** | **0** | 6 | 67 |

三条读法（口径必须写清，不能混算）：

1. **独立渠道确认"同日一致"**：127 条带值样本与 canonical **逐位一致，冲突 0**。这是本项目第一次在 100+ 规模上拿到非东财系的同日数值证据（EID 是官方披露，与东财/蛋卷/腾讯无上游共享关系）。
2. **"无记录"不是"渠道缺失"**：missing_on_as_of 29/30、historical_gap 20/20、never_nav 16/20 在官方窗口内连一条披露行都没有 → 旁证这些日期本来就没有正式净值（周披露基金的非披露日、从未披露的新基金），与 §4 披露日历、§7 伪缺口结论互证。
3. **"只有日期"是独立证据，但不能当数值证据**：6 条只有 valuationDate 没有净值，只能证明"那天披露过"，不能证明数值，也不参与一致率分母。

**边界**：这批证据不落库、不参与 gate，`date_shift_confirmed` 仍恒为 0（`_third_party_confirms()` 只读库内非东财系同日同值）。要让它成为 confirmed 的正式依据，需要新增证据表 + 迁移 + 抽样预算控制，属部署后事项。

## 4. 预期披露日历（m07700 §四）

模块 `fund/fundana/navcadence.py`：daily / weekly / irregular / lifecycle_pending / unknown_schedule 五类，**PIT 推断**（只用 `nav_date <= as_of` 的历史，不用未来数据反推历史应披露日）。

判定要点：

- 交易日用工作日近似（不含节假日表），`weekdays_between` / `next_weekday`。
- 周更识别必须同时满足：末尾连续两个间隔落在 4–7 个交易日（`trailing_weekly_run >= 2`）**且**存在稳定星期几（`cadence_weekday`，最近 26 次披露的众数星期，需 ≥ max(3, len/2)）。缺一回落 daily/irregular。
- 收紧前后：一度判出 468 只 weekly（其中 137 只没有稳定星期），会把真实缺口标成 not_expected → 收紧后 331 只。
- `gap_state` 的 weekly 判据不用"星期几集合"（换挡期混合会全判 due），改用前后两次真实披露的跨度：缺口日前后相隔 ≥4 个交易日 → `not_expected`。

影子结果（8,228 只应披露池，business_date=as_of=2026-12-08）：

| 口径 | 分子/分母 | 值 |
|---|---|---|
| exact_date_coverage | 7,502 / 8,228 | **91.18%** |
| expected_disclosure_coverage | 7,454 / 7,649（仅 daily 类） | **97.45%** |
| usable_nav_coverage | 8,003 / 8,228 | **97.27%** |
| overdue_disclosure_rate | 195 / 7,980 | **2.44%** |
| unknown_schedule_count | 80（其中 27 只有可用净值） | 不默认排除 |

分类：daily 7,649 / weekly 331 / irregular 47 / lifecycle_pending 121 / unknown_schedule 80。
60 日窗口敏感性（窗口起点 2026-10-09 为自然日，含 42 个工作日）：daily 7,626 / weekly 375 / irregular 25 / lifecycle 121 / unknown 81。

**口径纪律**：91.18% 是 Gen96 生产口径（8,228 池）；97.45% 与 97.27% 是影子口径，**不得替代生产 90% 门槛的读数**，也不得用宽限期提高正式覆盖率。新口径仅影子计算，未接管 `freshness` 与 `gate`。

## 5. 缺口队列（m07700 §五）

真因（推翻"优先级倒挂"的初判）：`take_gaps` 的 `ORDER BY priority, gap_date, attempts, fcode LIMIT limit`，daily 调用 `limit = collect.gap_queue_max = 500`；priority 5 的 missing_on_as_of 471 + never_nav 29 恰好占满 500 → priority 20 的 historical_gap 一条都进不来。运行 `20261209T073001-daily-bf3406` 的 stage seq=6 记录：attempted 500、resolved 15、still_missing 458、fetch_failed 27、by_reason{missing_on_as_of: 473, never_nav: 27}。发现侧同样被 500 截断（`nav_gap_discover` 报 `skipped_over_limit=true`）。

修复（隔离库验证，未部署）：

- 迁移 `0051_gap_schedule_state.sql`：`nav_gap_queue` 增 `schedule_class / gap_state / state_reason / state_checked_at` + 索引；只记状态，不改 attempts/next_attempt_at/gave_up_at，**不删行**。
- `refresh_gap_states()` 按 PIT 分类给未解决缺口打状态；`plan_gaps()` 分类配额（missing 50% / historical 30% / never 20%）+ 等待加权（每 3 天 −1，最多 −18）+ 余额回填；`take_gaps` 改为薄封装。
- gave_up 仍计入未解决；`not_due` / `not_expected` 不重复请求。

隔离验证（`gap_queue_drill_result.json`，2,096 条真实缺口 + 695 只基金元数据 + 26,791 行净值灌入独立库）：

| 方案 | 500 配额下的分配 |
|---|---|
| 旧 ORDER BY | missing 471 + never 29 + **historical 0** |
| 新 plan_gaps | missing 179（全部 due）+ never 50（全部 due）+ historical 271（配额 150 + 余额 121） |

模拟三轮消费：500 → 265（全 historical）→ 0，全部 due 工作在 2 轮内消费完，无永久饥饿，未解决行数仍为 2,096。

状态重分类：due 765（historical 536 / missing 179 / never 50）、not_expected 945（historical 932 / missing 13）、not_due 386（historical 18 / missing 279 / never 89）。

## 6. DJ-03 分页与后端份额（m07700 §六）

分页（`fund/fundana/source6/dj.py`）：停止条件 empty_page / repeated_page / reached_total / max_pages(40) / error；页内同日重复以后出现者覆盖并计 `revisions`；输出按日期升序。默认 size=20 时 213907 需 26 页、213007 需 226 页，因此生产必须显式 `size=1000` + 分页预算。

五只后端份额逐只核验（`dj_backend_shares.json`，52 次 GET 全 200）：

| 代码 | 蛋卷 | 东财 | 结论 |
|---|---|---|---|
| 213907 | 508 行（2024-11-06~2026-12-08） | HTTP 200 + 404 HTML | 唯一有真实数据；与前端 213007 在 508 个重叠日 unit_nav 完全相同 |
| 000108 / 001002 / 041009 | result_code 600001「该基金暂不销售」，0 行 | 404 HTML | 无数据 |
| 051011 | 有档案但 unit_nav 恒 0.0000、净值 0 行 | 404 HTML | **假阳性**，不得按"有档案"入池 |

**不得把前端份额数据复制给后端份额**：①覆盖（前端 4,509 行 vs 后端 508 行，复制会凭空写 4,001 个无源日期）②身份（213907 档案 fd_status=12/fund_status=4，后端收费已终止）③计量（后端自成一族，同一基金在研究池出现两次）④无兜底（`grep nav_sig fundana/screen/` 无结果，指标层不认识份额族）。

覆盖率影响：只补 213907 → 7,503/8,228 = 91.19%（+0.01pp）。五只全在 `should_disclose` 池的 `no_nav_never`；32 只后端份额占 40 只 no_nav_never 的 80%。

## 7. 影子运行与去重明细（m07700 §三.8）

样本 71 只（screening 25 / missing_on_as_of 12 / never_nav 12 / historical_gap 12 / new_fund 10）。

去重后（`shadow_run.dedup`，逐基金口径，合计 71）：

| 分类 | 只数 |
|---|---|
| 被接受且腾讯有 12-08 观测、蛋卷也有 | 25 |
| 被接受且仅腾讯有 12-08 观测 | 16 |
| 两源均无 12-08 观测（真 missing） | 30 |

因此 **accepted 41 + missing 30 = 71**。此前报告的 `accepted 41 + stale 8 + missing 55 = 104` 是**多阶段/逐源事件混算**：55 = 真 missing 30 + 跨源抽样代码 25（它们已被腾讯接受却因 `if code not in cross` 未从待办集合移除，属 chain 记账缺陷，已修）；stale 8 是逐源 stale 事件，不与基金只数相加。

同日比较：腾讯 same_day_match 48、shadow_only 1；蛋卷 same_day_match 25；conflicts 0。请求成本：TX-01/02 2 次 5,494B；DJ-03 25 次 1,268,119B；TX-03 27 次 822,896B；失败 0。

## 8. 增量覆盖与缺口回补

| 场景 | 结论 | 证据 |
|---|---|---|
| never_nav 139 只 | 蛋卷 7 只有数据、5 只有指定日；腾讯 2 只、0 只有指定日；EID 0 → 并集 5 只（+0.06pp） | `dj_scan_result.json` / `tx_scan_result.json` |
| missing_on_as_of 30 只抽样 | 蛋卷 30/30 有历史数据但 0 只有 12-08；腾讯 30/30 有数据、0 只有 12-08 | 同上 |
| historical_gap 48 个缺口日期 | 腾讯覆盖 0、蛋卷覆盖 0 | `gap_backfill_result.json` / `gap_dj_result.json` |

**表述纪律**：三源都没返回指定日期，只能说明"这三个渠道在当日无数据"，不能证明基金未披露；canonical 有新日期而备用只回旧日期时，归为"备用渠道滞后/待验证"。48 个缺口日期不能外推全部 1,486 条。

## 9. 故障切换与回滚（m07700 §十 / §十三）

测试 `fund/tests/test_source6_failover.py` 16 项 + `test_source6.py` 32 项 + `test_source6_contracts.py` 24 项 = 72 项全绿。覆盖：主源超时回落、stale 不当最新、全 stale → ControlledSkip、主源缺只由备用补、429 换源、部分成功记 missing、意外异常不中断、not_comparable 拒绝、非 official_nav 拒绝（估值隔离）、无裁判冲突 unresolved、裁判确认、裁判与两方都不同、不同日期同值判 date_mismatch、观测 UPSERT 按日期分行整体替换（F-24 防复现）。

回滚分层（写进 readiness 与 plan）：

- 影子采集 / EID 只提供证据 → 关闭通道即停止后续行为，**不涉及数据库**。
- TX 进入 canonical 后 → 必须能按 `(code, nav_date, source_id, obs_id)` 定位受影响净值、指标与 publication，重融合 + 指标重算 + 重发；**不得宣称不涉及数据库**。
- 任何模式都不删历史 publication 与原始证据。

## 10. 不可验证项（不得写成已验证）

1. EID 披露时刻：端点无该字段，永久标记不可得，不用 `valuationDate` 代替。
2. EID HTTPS：实测不可用，传输完整性无保障。
3. 各接口的许可与长期使用授权：**UNKNOWN**；无 API Key ≠ 已获授权，正式接入前需明确合规边界。
4. 蛋卷与东财的上游是否同源：无证据，只能停在 `different_vendor_unverified`。
5. 1,486 条 historical_gap 的全体可回补性：只测了 48 个缺口日期，不得外推。
6. 全市场货基：本项目宇宙不含货币基金，相关分支未在真实数据上验证。

## 11. Stage 6.2 增补证据（2026-12-09，rc18/rc19）

本节数字来自 `stage6_source_test_results.json` 的 `dj_pagination` / `eid_evidence` / `gap_reclass` 段；执行环境是**真实 0050 生产副本**（卷 `fundana-p62`，DB 7.6GB + reports 522MB），不是合成库。

### 11.1 DJ-03 分页与增量份额逐只核验（`dj_pagination_result.json`）

| 代码 | 单页 size=1000 | 分页 size=100 | 是否一致 | 结论 |
| --- | --- | --- | --- | --- |
| 213907（宝盈增强收益债券A/B 后端） | 508 行，total_items 508 | 6 页、508 行、stop_reason `reached_total`、repeated_pages 0、revisions 0 | **equal=true** | **唯一真实增量**：东财 `em_pzd` 对该份额 `provider_null`（`缺少 Data_netWorthTrend`，2026-11-05），蛋卷有 508 行真实历史，2026-12-08 unit_nav 1.4482 |
| 028480 / 028481 / 029576 / 029577 | 各 1 行、total_items 1 | 同 | equal=true | `incremental_value=single_row_at_par`、`placeholder_suspect=true`：仅 2026-12-08 一行且 unit_nav=1.0000，疑似发行期/占位，**未经成立日确认不得当正式净值** |

- 越界页（page=99）一律 0 行且 `total_items=0` → 不能用越界页判断是否有更多数据（第一轮结论修正）。
- 这 5 只全部在生产 `nav_gap_queue` 的 `never_nav`（priority 50、attempts 0、context `b1799ce0…`），`universe_scope` 12-07 行 `reason=no_nav_never`、`included=0`。
- **不得把前端份额净值复制给后端份额**：213007 有 4,509 行、213907 只有 508 行，复制会凭空写 4,001 个无源日期；且后端收费已终止（`fd_status=12/fund_status=4`）。

### 11.2 EID 官方证据落库（`shadow62.db` 的 `eid_evidence` 表）

把已采集的 74 个证据文件（`eid_evidence/` 54 + `eid_evidence_shift/` 20）解析入库，**不再发请求**：

| channel | 含义 | 条数 | 只数 |
| --- | --- | --- | --- |
| `value` | 有 valuationDate 且有 shareNetValue，可做数值裁判 | 26 | 26 |
| `date_only` | 有 valuationDate、无 shareNetValue，只能证明「官方在某日有披露记录」 | 45 | 25 |
| `no_record` | 窗口内无任何记录，**不等于已证明未披露** | 3 | 3 |

**这是本轮修掉的口径缺陷**：旧实现把「官方没给数值」和「官方没披露」都记成 `no_record`，会把 `date_only` 显示成「官方没披露」。落库约束：`evidence_id = sha256(code|window_start|window_end|observed_at)` 主键 + `INSERT OR IGNORE`，只追加不改写（对应 m08764 §七「禁止重新引入 INSERT OR REPLACE 覆盖历史观测证据」）；`stats()` 输出 `eid` 段（channel/条数/只数/`SUM(has_value)`）。

边界：证据**不落生产库、不进 gate**；`date_shift_confirmed` 的判定入口仍是 `cross._third_party_confirms()`，当前恒 False。

### 11.3 0051 缺口状态重分类与队列公平消费（生产副本实测）

`refresh_gap_states`（披露日历 × 缺口状态）在 2,087 条未解决缺口上的结果（生产副本迁移后状态）：

| 状态 | 条数 | 说明 |
| --- | --- | --- |
| `not_expected` | 1,362 | 该日不属于该基金的预期披露日（其中 **historical_gap 里 weekly+not_expected = 1,349**，即伪缺口主因） |
| `not_due` | 510 | 未到下次预期披露日（missing_on_as_of 里 weekly not_due 402、lifecycle 13） |
| `due` | 215 | 确应披露而未取得（historical daily 46 / irregular 16 / unknown 40 / weekly 8；missing daily 42 / unknown 6 / weekly 5；never unknown 48） |

**饥饿修复的对照实验**（同一份 2,087 条队列，`gap_reclass_result.json`）：

| 取数方式 | historical_gap | missing_on_as_of | never_nav | 合计 |
| --- | --- | --- | --- | --- |
| 旧 `ORDER BY priority, gap_date, attempts, fcode LIMIT 200` | **0** | 200 | **0** | 200 |
| 新 `plan_gaps`（配额 50/30/20 + 等待加权，连跑 2 轮） | **110** | 57 | 48 | **215** |

第 3–6 轮 `eligible=0`（全部进入退避），`gave_up=0`，`max_attempts=2`，`resolved_7d=26`。结论：配额制让 priority=20 的 historical_gap 真正拿到执行机会，同时没有把 missing/never 挤掉。

### 11.4 与 F-30 的关系

缺口重分类改变的是「该不该去补」，不改变「补到的东西算不算新证据」。因此同日重跑仍必须由 `publish.signature` 的输入指纹判定是否发布（§`findings_closure_matrix.md` F-30 段）：指纹含 `nav{date,rows,sha256}`、`universe{hash,size,covered}`、`metric{rows,max_end}`、`thresholds{batch_id,rows,created_at}`，**不含** `universe.context_id`（每轮都变，会把「无变化」误判成「有变化」）。

### 11.5 本轮仍未验证（不得写成已验证）

- EID 无披露时刻字段、仅 HTTP → 不能作为「当日已披露/未披露」的判定依据。
- TX-01 的容灾价值尚未在真实主源故障下演练（只在故障注入测试里验证行为）。
- 后端份额 213907 的 508 行历史尚未回灌生产（本轮不写 canonical）；4 只 par=1.0000 的份额未确认是否发行期占位。
- 蛋卷对同一基金的多份额族覆盖（前端/后端）未做全量盘点，只做了 5 只定向核验。

### 11.6 TX-01 最新净值影子与 TX-03 长历史缺口回补（2026-12-09 14:26–14:32）

目标池从生产副本（`fundana-p62`，business_date/nav_as_of = 2026-12-08）导出，见 `tx_pool.json`：
screening 随机 200（池内共 7,504）、missing_on_as_of 随机 60（共 473）、never_nav 随机 40（共 137）、
historical_gap 随机 60（共 496）、historical_gap 中 `schedule_class=daily AND gap_state=due` 的 18 只（共 18，含 46 个缺口日）。
canonical 快照 = 该副本 `fund_nav_daily` 的 2026-12-08 共 7,779 行。脚本 `tx_shadow.py`（`tx01`/`tx03` 两段）、`analyze_tx.py`；
原始响应与观测写入 `shadow62.db`（`raw_object` + `nav_obs`），结果 `tx_shadow_result.json` / `tx_shadow_analysis.json`。

**TX-01（`https://qt.gtimg.cn/?q=jj<code>,...`，40 只/请求，9 请求，0 错误）**

| 池 | n | TX 观测净值日 | 判定 |
| --- | --- | --- | --- |
| screening | 200 | **200/200 = 2026-12-08** | same_day_match 200、mismatch 0 |
| missing_on_as_of | 60 | 60 全部 **早于** 12-08 | 同日可补 **0** |
| never_nav | 40 | 40 无行（日期字段为空） | 无观测 |
| historical_gap | 60 | 58 早于 / 2 等于 12-08 | 同日可补 0 |
| historical_due | 18 | 14 无行 / 4 早于 12-08 | 同日可补 0 |

- 覆盖：350 只中 310 只有观测（88.57%）；延迟 p50 **142ms**、max 192ms；单请求 40 只、平均 ≈5.6KB。
- 结论：**TX-01 可作为 screening 池的容灾备用**（200/200 同日同值、零冲突、零失败），
  但**不能补当日缺口**（missing_on_as_of 60/60 的 TX 值都早于当日，never_nav 40/40 无行）。
  这与 §8 的「当日缺口三源都补不了」一致，是第二个独立证据。

**TX-03（`https://stockjs.finance.qq.com/fundUnitNavAll/data/year_all/<code>.js`，1 只/请求，38 请求，0 错误）**

| 指标 | 值 |
| --- | --- |
| 请求数 / 失败 | 38 / 0 |
| 长历史样本 | 006045 1,751 行（2019-08-28→2026-12-08）、003163 2,477 行、008226 1,640 行 |
| 真实缺口日（18 只 / 46 个） | **可补 0 个（0.00%）** |
| 失败原因 | 缺口日 TX-03 本身也没有该日净值（例：006045 数据到 12-08，但 12-07/12-04/12-03/12-02 四天在腾讯同样不存在） |

- 结论：**这批「daily 节奏 + due」缺口不是渠道缺失，而是基金当日确实未披露**——第三方渠道（腾讯）也没有，
  与 EID 官方抽样（historical_gap 20/20 无记录）互相印证。
- 限定：样本只有 18 只 / 46 个缺口日，**不能推广成「全部历史缺口都无法补全」**（m08764 §八）。
  TX-03 的长历史价值仍在（单只 1,700–2,500 行、覆盖 2016 年至今），但本轮没有找到它能补的真实缺口。

## 12. 复现命令

```
# 接口实测（只读 GET，留原始 body 到 evidence/）
.venv/Scripts/python.exe audit/2026-12-api-audit/stage6/probe6.py

# 生产分层抽样（只读，容器内执行）
docker exec -i fundana-api python - < audit/2026-12-api-audit/stage6/export_prod.py

# 影子运行（写独立 shadow.db）
docker run --rm -v C:/Users/nick/Documents/fund/fund:/w -w /w fundana:1.0.2-rc14 \
  python -c "import runpy; runpy.run_path('/w/audit/2026-12-api-audit/stage6/shadow_run.py', run_name='__main__')"

# 披露日历影子（只读生产）
docker run --rm --entrypoint python -v C:/Users/nick/Documents/fund/fund:/w:ro -w /w \
  -v fundana-var:/app/var:ro -e FUNDANA_ROOT=/app fundana:1.0.2-rc14 \
  -c "import runpy; runpy.run_path('/w/audit/2026-12-api-audit/stage6/disclosure_shadow.py', run_name='__main__')"

# 缺口队列隔离演练
.venv/Scripts/python.exe audit/2026-12-api-audit/stage6/gap_queue_drill.py

# 结构化结果汇总（唯一数字来源）
.venv/Scripts/python.exe audit/2026-12-api-audit/stage6/build_results.py
```

## Stage 6.3 追加（2026-12-09 17:15，rc26，隔离）

| 项 | 结果 |
|---|---|
| 0050→0052 迁移（真实生产副本） | 应用 0051+0052，表 73；二次 `bootstrap --migrate` → `迁移: 无新增` |
| 0045→0052 迁移（第四阶段状态包副本） | 一次应用 7 个迁移（0046–0052），表 73 |
| API（rc23 + 0052 库 + 生产 reports 只读，18091） | 10 接口全 200；`health/daily` 200 warn（stale 45min，心跳旧值）；`publications/current` = gen96 |
| 无 force daily（gen96 副本 + 真实 reports） | 两次 `controlled_skip`，`reason=no_new_effective_date`，`prev_effective_date=2026-12-08 (source=run_context)`、metric 96.46、scope 91.2 |
| 有变化时发布 | **F-38 阻断**：rc24 22.95%（1,997）/ rc25 22.18%（1,930）/ rc26 22.15%（1,928），均 `publication_blocked: validation_date_alignment` |
| F-37 效果 | 隔离副本同一库同一业务日 `nav_as_of` 由 2026-12-04 变 **2026-12-09**（池 8,742 / covered 7,771 / 88.89%） |
| 影子库 shadow63.db | nav_obs_v2 25,661 行 / fetch_event 70 / raw_object 56（sha 去重）；比对 same_day_match 143 / mismatch 0 / shadow_only 11 |
| DJ-03 | 000003 分页 5 页 3,318 行（生产第一页仅 20 行）；213907 六页 508 行；028480/028481/029576/029577 各 1 行 1.0000 → placeholder_suspect |
| EID-01 | 200 请求 / 199 只 / 带值 127 / 仅日期 6 / 无记录 67；127/127 同日一致、0 冲突；证据表只追加 |
| TX-01 | 154 只 5 请求、p50 40ms、12-08 新鲜 131 只；故障注入 6 场景符合预期 |
| TX-03 | 48 个历史缺口 0 回补；18 只 46 个缺口日 0 回补 → 保留长历史容灾候选，不再扩采 |

**结论不变**：本轮仍无生产写入；F-38 未修前，1.0.2.1 不具备上线条件。


---

## Stage 6.4 追加（2026-12-09 21:20）：从单次脚本到可重复的影子任务

### 1. 影子任务机制（audit/2026-12-api-audit/stage6/shadow_task.py）

| 能力 | 实现 |
| --- | --- |
| 稳定任务身份 | run_id = shadow6-<slot>（slot=业务日）；shadow_ledger.json 记 ok/partial/失败 |
| 重复保护 | 已 ok/partial 的 slot 直接返回 duplicate_task；--force 才重跑 |
| 断点恢复 | --resume 按 nav_obs_v2 WHERE run_id 跳过已落库 code（本轮实测 resumed_codes 152） |
| 重试与退避 | 每源 2 次指数退避；EID 固定 6s 间隔 |
| 幂等 | raw 按 sha256、观测按 (code, vendor, nav_date)、证据按 evidence_id |
| 运行台账 | 结束写 source_run（planned / fetched / parsed / failed / note） |

实测（slot 2026-12-09，--force 终版）：status ok、0 errors、TX-01 2 请求 4,000B p50 482ms obs 40、DJ-03 11 请求 102,998B p50 89ms obs 1,512 codes 6、EID-01 20 请求 12,513B（value 4 / no_record 16）。

**真实交易日计数：1**（12-09）。同一 slot 重复运行不产生第二天，不得把重跑当多日。

### 2. shadow63.db 现状

| 表 | 行数 | 说明 |
| --- | --- | --- |
| nav_obs_v2 | 56,095 | danjuan 55,770（67 只，2013-03-22..2026-12-09）/ tencent 307（154 只）/ csrc 18（18 只） |
| fetch_event | 199 | 逐请求事件 |
| raw_object | 103 | 原始响应 sha256 |
| eid_evidence | 293 | value 205 / date_only 52 / no_record 36 |
| compare / conflict | 0 / 0 | 本轮未跑批量比较 |
| source_run | 1 | shadow6-2026-12-09 20:10:22→20:12:27 |

### 3. DJ-03 分页与语义

- 5 只样本 equal_single_vs_paged 全 true（分页不改变结果）；213907 **508 行 / 2024-11-06..2026-12-08 / 12-08 unit 1.4482**；028480/028481/029576/029577 各 1 行 1.0000 → placeholder_suspect（不计增量）；越界页返回 0 行且 total_items=0。
- value 与 nav 同值 → 是单位净值；无分红信息 → 累计净值只能标 accum_proxy，不得复制成累计净值。
- **融合预演（隔离 s64-b）**：插入 508 行后 metrics 为 213907 生成 9 行（7/30/90/…/1825），undefined_reasons_json 含 return_basis:accum_proxy；**publish 被 provenance_integrity 拒绝**（gate.py:975-1003 要求 raw_sha256 在 raw_object 中存在，直写行没有）→ 结论：DJ 要进正式链路，必须先落 raw_object。回滚删行后发布 gen97 正常，但留下 9 行指标（F-44）。

### 4. EID 证据落库

- 历史 200 抽样只留在 JSON/HTML，eid_evidence 原为 0 行；本轮 eid_backfill63.py 只追加不请求，导入 54 + 20 + 199 = **273 个文件**，插入 273、唯一 evidence_id 273、冲突 0；加上影子任务新采 20 条 → **293 行**。
- 证据身份 = sha256(code|window_start|window_end|observed_at)，不同请求/重试/批次不冲突。
- 通道口径：value 205 / date_only 52 / no_record 36。**仅日期 ≠ 有效正式净值；无记录 ≠ 未披露；请求失败 ≠ 无记录。**

### 5. TX-01 容灾价值（不是样本数）

池 350 / 9 请求 / p50 142ms；screening 200/200 same_day_match；missing_on_as_of 60 全 shadow_only；never_nav 40 missing_both；historical_gap 58 shadow_only + 2 match；historical_due 18 → 6 shadow_missing / 8 missing_both / 4 shadow_only。

**结论**：131/154 目标日可得（约 85%）只说明能取到，当日真实缺口可补 **0** —— 容灾价值在主源故障能顶上，不在补当天缺口。TX-03 46 个真实缺口日可补 0，保持长历史候选。

### 6. 生产 raw 真实体量（只读）

910 个 .gz / 89,090,506 B；raw_object 91,973 行（original 91,948 / refetch 25）；净值行引用 8,738 个 sha 中 **8,051 个无文件**；状态引用 22 个中 8 个无文件。隔离库 raw 只有 90MB，**不能用来估算生产备份的 raw 体积与耗时**。

### 7. 故障切换证据（沿用 Stage 6.1 的 16 项 + 本轮补充）

主源 timeout 回落 / 全 stale → ControlledSkip / 主源缺只由备用补 / 429 换源 / 部分成功记 missing / 全源失败 ControlledSkip / 意外异常不中断链 / not_comparable 拒绝 / 无裁判冲突 unresolved / 裁判确认或与两方都不同。**不同供应商 ≠ 上游独立**；腾讯不得仅凭与昨日相同获得当日日期。

---

## Stage 6.5 追加（2026-12-10 09:50）：从接口验证推进到融合闭环

上面各节是 Stage 6.1-6.4 的接口层结论，未变；本节只记录本轮新增的「真实采集 → 融合 → 指标 → 撤源 → 再启用」闭环证据。

### 8. DJ-03 首个完整融合案例（213907）

| 步骤 | 结果 |
| --- | --- |
| 真实分页采集 | `dj_nav_paged` page=1&size=1000 → 509 条（2024-11-06 至 2026-12-08），page=6 为空；2 页写入 canonical |
| 融合 | inserted **508**、skipped_existing 0、conflicts 0、raw_missing **0**；`acc_nav` 与 unit 相等时置 NULL（不编累计净值） |
| 指标 | `compute_fund(213907, as_of=2026-12-08)` 9 周期、nav_sig `e774ccb0...`；17 条 undefined（insufficient_points 508<1008、coverage_gap 1063d 等）→ **508 条不足以支撑长周期** |
| 撤源 | archived **508**、metrics `stale 9 / input_row_missing / archived 9` → 指标 0 行，旧值不再参与筛选 |
| 再启用 | 再融合 inserted 508；紧接着重跑 inserted 0 / skipped 508（幂等），重算 nav_sig 不变 |
| 白名单 | `retract_source(em_lsjz)` 抛「来源不在可融合白名单」 |

### 9. TX-01 容灾（S1-S7，真实响应）

40 只样本（20 只删 12-09 canonical 作缺口、20 只保留）：S1 只填空档 inserted **20** / skipped_existing **20** / raw_missing 0；S2 腾讯只返旧值 **0 只**；S3 真实同日冲突 **0**；S4 注入冲突（明确合成）009599 canonical 2.008 vs source 1.008 → conflicts 1；S5 主源恢复（DJ 重融合）inserted 22 / skipped 25,237；S6 关闭备用 archived **20** + metrics `stale 20 / nav_sig_mismatch / archived 20 / recomputed 2`；S7 再启用 inserted 20、幂等再跑 0/20。

### 10. 影子双目标日比较（compare 已非 0）

run `stage65b-20261210T081345`，60 只样本、canonical 12-08 与 12-09 各 36 只：目标日 12-08 时 TX/DJ 均 `date_mismatch 36 / missing_both 18 / shadow_only 6`；目标日 12-09 时 **TX `same_day_match 36`**（与 canonical 12-09 逐只一致）、DJ 36 shadow_older（备用滞后）；**conflicts 0**；30 条 errors 全是 DJ `items 为空`（不覆盖该类份额）。**同日不同值才算冲突，日期不同只记 date_mismatch + direction** —— 这条语义是本轮修掉的旧错误（上一版把日期差异记成 48 条 unresolved 冲突）。

### 11. EID 证据幂等

同一批证据导入两次：`eid_evidence` **74 → 74**（evidence_id = sha256(code|window|observed_at)，INSERT OR IGNORE）。文件级渠道 value 26 / date_only 45 / no_record 3；历史「293 条 / value 205 / date_only 52 / no_record 36」是**记录级**，与文件级不是同一单位。
