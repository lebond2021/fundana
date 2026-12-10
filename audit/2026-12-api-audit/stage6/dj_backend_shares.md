# Stage 6.1 后端份额净值核验（5 只）

**结论**：5 只全部属于正式应披露池，但只有 **213907** 存在可用净值（蛋卷 508 行，2024-11-06~2026-12-08，无日增长率/无累计净值）；其余 4 只两个来源均为空。**不得把前端份额净值直接复制给后端份额**——即使 213907 与 213007 逐日完全一致，复制仍会凭空补出 4001 个无源日期并造成重复计量。

## 1. 逐只结果

| fcode | 名称 | 前端 | 蛋卷行数 | 蛋卷区间 | 净值=前端 | 东财 | 在池 | 库内 | verdict |
|---|---|---|---|---|---|---|---|---|---|
| 213907 | 宝盈增强收益债券A/B(后端) | 213007 | 508 | 2024-11-06~2026-12-08 | 是（508/508） | 404 | 是 | 0 行 | PARTIAL_SINGLE_SOURCE |
| 000108 | 富国稳健增强债券A/B(后端) | 000107 | 0 | — | 无可比 | 404 | 是 | 0 行 | NO_SOURCE |
| 001002 | 华夏债券A/B(后端) | 001001 | 0 | — | 无可比 | 404 | 是 | 0 行 | NO_SOURCE |
| 051011 | 博时信用债券A/B(后端) | 050011 | 0 | — | 无可比 | 404 | 是 | 0 行 | NO_SOURCE |
| 041009 | 华安稳定收益债券A(后端) | 040009 | 0 | — | 无可比 | 404 | 是 | 0 行 | NO_SOURCE |

- 213907：蛋卷档案 fd_name=宝盈增强收益B、fd_status=12、fund_status=4（后端收费已终止）；size=1000 时 total_pages=1，page2/3 为空。
- 000108 / 001002 / 041009：蛋卷返回 `{"result_code":600001,"message":"该基金暂不销售"}`，净值 0 行。
- 051011：**有档案无数据**——/djapi/fund/051011 返回完整元信息，但 unit_nav 恒为 0.0000、净值历史 0 行。只看 info 接口会误判为"可补"。

## 2. 关键核验

**净值是否等于前端**：213907 与 213007 在 508 个重叠交易日 unit_nav 完全相同（0 处差异，2026-12-08 均为 1.4482）。"后端收费不改净值"在数据上成立，但这不构成复制许可（见 §4）。

**蛋卷字段**：前端 213007 的 items 是 `{date, nav, percentage, value}`，1000/1000 行有 percentage（日增长率）；后端 213907 只有 `{date, nav, value}`，**0/508 行有 percentage**。`value` 恒等于 `nav`，不是累计净值（213007 当日 DB acc_nav=2.1734，dj value=1.4482）。累计净值与日增长率两个来源都不提供。

**翻页陷阱**：默认 size=20，213907 需 26 页、213007 需 226 页；不传 size 只拿 20 行（213907 截成 3.9%）。page 越界时 total_items 返回 0 而非真实总数，不能用第 2 页反推。

**东财根因**：5 个后端代码的 pingzhongdata 全部返回 **HTTP 200 + 404 HTML**（3814 字节，title=页面未找到-东方财富网）。生产库 fetch_log（id 103973/104001/62627/62595/62593 等）记为 `provider_null / 缺少 Data_netWorthTrend`，属业务侧误判——实际是代码级 404，重试不会恢复。

**与库一致性**：5 只后端在 fund_nav_daily 均 0 行，全部在 nav_gap_queue（gap_date=2026-12-08）。对 5 个前端代码抽 5 个日期（2024-11-06 / 2025-01-02 / 2025-06-30 / 2026-12-07 / 2026-12-08）比对蛋卷与库，**25/25 完全一致**，说明蛋卷可信、库未失真。

## 3. 是否属于正式应披露池：是

universe_scope_v2（context_id=b1799ce03464e95a2640773c833799d2）中 5 只均为 `pool='should_disclose'` / `included=1` / `disclosure_expected='yes'` / `reason='no_nav_never'`。判定逻辑在 `fundana/universe.py:161`：last_nav 为 NULL 且超宽限期 → 进分母但不进 screening。

32 只后端份额全部落在该池；它们是 8228 分母中 40 只 no_nav_never 的主体（32/40=80%）。当前不参与打分（screening=7502 只，均有当日净值）。

## 4. 不得复制前端数据的四条理由

1. **覆盖**：前端 213007 蛋卷 4509 行（2002-10-22 起）、库 4511 行（2008-05-15 起）；后端 213907 只有 508 行（2024-11-06 起）。复制会写入 4001 个无源日期，把"从无净值"伪装成完整历史。
2. **身份**：213907 的蛋卷档案 fd_status=12/fund_status=4（后端收费终止），前端 213007 是 1/0。净值相同不等于份额相同。
3. **计量**：fund_family 中后端自成一族（如 `富国基金::富国稳健增强债券A/B(后端)`，member_count=1），`fundana/screen/pool.py` 按 family_id 去重 → 复制后同一基金在研究池出现两次。
4. **可检测性**：fund_metric 按 fcode 存，两条序列 nav_sig 会完全相同；`grep nav_sig fundana/screen/` 无结果，目前没有去重校验兜底。

若确需补，只能带显式 provenance（`nav_source='dj_backend_mirror'` + `derived_from=<front>`）并排除在 screening 与覆盖率分子之外——当前代码无此通道。

## 5. 补全后受影响的指标重算范围

- 直接：该 fcode 的 `fund_metric` 9 个周期（`fundana/metrics/contract.py:8`：7/30/90/180/365/730/1095/1460/1825）+ `fund_metric_daily`（`engine.py:13` DAILY_PERIODS=90/365/1095）新增行；`nav_signature`（`engine.py:33`）变化使缓存失效重算。
- 入口：`fundana/metrics/engine.py:24` `load_series()` 是唯一数据入口；`engine.py:72` 按周期切窗（`window.py:68`、`window.py:100` 的相邻日间隔决定 gap/cadence）。
- 全局：`fundana/metrics/engine.py:194` `market_as_of()` 取全市场 MAX(nav_date)，补入日期若晚于当前市场日会推移全市场 as_of。
- 尾部/时点/可比性：`metrics/tail.py:62`、`metrics/tail.py:173`、`metrics/pit.py:62`、`metrics/comparability.py:103`。
- 筛选侧：`fundana/screen/oos.py:164` 要求 `acc_nav IS NOT NULL`——蛋卷不给累计净值，后端份额即便补入也进不了 OOS；`fundana/screen/engine.py:1332` 的 as_of 取披露日。
- 覆盖分母：`fundana/universe.py:161`、`fundana/navcadence.py:421`、`fundana/runcontext.py:125`。分母不变、分子 +1（仅 213907）→ 7503/8228 = **91.19%**（原 91.18%）。

## 6. 建议动作

- 213907：可有限补 508 行，标注 `nav_source='dj_backend_mirror'` 与覆盖区间，不进 screening、不计覆盖率分子；或维持缺口并标注 `single_source_partial`。
- 其余 4 只：维持 `no_nav_never`，把 em_pzd 对这些 key 的重试降级（404 恒定，重试是纯噪声），并在 source_state 记 `permanent_404`。
- 中期：为后端份额建 `legacy_backend` 独立池，从 should_disclose 分母剔除（需改 `universe.py:161` 的 classify，属代码变更，不在本次只读范围）。

---
证据：`dj_backend_shares.json`（同目录）、`_raw/`（52 个原始响应）、`_requests.json`（请求日志）。共 52 个 HTTP GET，全部 200，0 超时 0 限流。
