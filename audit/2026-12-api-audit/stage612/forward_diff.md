# 前瞻 forward 差异与窗口可行性（P1）

生成：2026-12-11 10:59 +08:00 · git fcd9d19 · production-readonly
证据：`forward_diff.json`（probe_forward_final.py）

## 结论

1. **24,581 是计数器读数，不是表行数**。它来自 gen98（2026-12-10T23:12）daily 的 forward.refresh_skipped.already_matured（due_only 评估中被跳过的 (fcode,horizon=30) 已成熟对）。当前 forward_observation 里 status='matured' 只有 **22,903 行**，差 1,678。
2. **22,903 由两个批次构成**：2026-12-10T22:38 一次全量重评估写入 20,839 行（10 个 cohort），2026-12-11T07:43 新增 2,064 行（2026-11-11 cohort 的 30d 到期）。11 个 cohort 有 matured，其余 13 个 cohort 全 not_ready。
3. **1,678 无法逐行归因**：forward_observation 没有历史行（is_revision 全 0、revision_of 全 NULL），只有 INSERT OR REPLACE 的当前态。结构上可确认 23:12 的 matured 集合比 22:38 批次多 3,742（24,581−20,839），之后部分行被改回 not_ready 或同键覆盖。这本身是审计缺口：状态变更没有留痕表。
4. **not_ready 的原因几乎全是「cohort 之后没有净值」**（no_nav_after_cohort 178,283 条）；30d 里真正因点数不足的只有 6 条（insufficient_points_7<17 4 条、insufficient_points_12<17 2 条），且这 6 条 end_date 已 ≤ 12-10。
5. **30d 实际表现（22,903 条）**：收益 mean −0.0948%、median −0.0315%、p10 −0.4811%、p90 +0.1851%、最差 −15.12%；负收益占 56.73%。回撤 mdd 中位 0.3794%、p90 0.8615%、>1% 的 1,402 条、>5% 的 19 条。路径：n_obs 中位 21、start_lag 中位 1 天、max_gap 恒为 3 天。
6. **费用口径**：total_return_pct 是区间净值原始收益，**未扣申购费/赎回费/销售服务费**，forward 链路没有费率参数；费用敏感性需在分析层用 fund_fee_meta 的 redemption_1y_pct/redemption_3y_pct 另算。

## 60 交易日非重叠窗口

- 可用交易日 6,484 天（2002-09-20 → 2026-12-10），按 60 天切分得到 **108 个非重叠窗口**。
- 最近三个：2026-04-08~2026-06-26（8,568 只有净值 / 中位 54 天）、2026-06-29~2026-09-18（8,145 / 中位 60）、2026-09-21~2026-12-10（8,568 / 中位 52）。
- **现有 forward 基础设施不能直接支持**：evaluate() 只认 horizons_days 枚举（30/90/180/365），cohort 由 publication 冻结，没有任意起点/长度参数；要做窗口需新增 window 评估器（可复用 _series/_observe 的 mdd 与收益算法）。
- 数据可用性没问题：近三个窗口每窗 ≥7,357 只基金有 ≥48 个净值点。

## 与任务书冲突

- 任务书把 24,581 当作「matured 数量」；它是 skip 计数器，且与当前 22,903 不可直接相减归因。
