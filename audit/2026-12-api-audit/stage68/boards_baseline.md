# Stage 6.8 · 八个榜单的科学性基线取证

> 只读取证：生产库 mode=ro 只读连接，未改任何代码/库/容器。
> 依据 run **20261209T073753-screen-a6bbca**（publication generation 96 的发布来源），nav/metric as_of **2026-12-08**，batch **daily-2026-12-08-v11**，config_hash abad5e67…56200，screen_contract screen-bond-v11-2026.12.7。
> 同日另有 run 20261209T213912-screen-4f437f（nav as_of 2026-12-04 更旧、未发布），仅作对照，不作基线。
> 行号引用：fundana/screen/engine.py、thresholds.py；docs/screening-rules.md（454 行）。

## A. 八榜真实目标与规则（代码 + 库）

| 榜 | 真实业务目标（依据） | 候选池 | 硬性资格 | 风险约束 | 排序键 | 持有期 | 数量（前值） |
|---|---|---|---|---|---|---|---|
| stable 稳健 | 全风格可持有的正式名单，定位「合格的风险过滤器」；docs L231-235、engine L2217/2239 | L9 通过池 105 | 9 项固定线（composite 62 / annual 2.0 / sharpe 0.8 / calmar 2.8 / nonneg 70 / mdd 2% / vol 6% / fee 0.90% / 3y 完整，thresholds L70-85）；L8 经理≥365；L8R 风险门；份额≥0.5 亿 | mdd≤2%、vol≤6%、nonneg≥70 | rank_score=0.85·composite+0.15·pct(return_6m)（ADR-062），换手抑制扣分≤5 | 6–12 月（return_6m 入排序） | **56**（36） |
| enhanced 增强 | 一级/二级/转债单独赛道，用同业相对分位替代统一绝对线，避免风险敞口混比；thresholds ENHANCED_RELATIVE、docs L167-178 | L6E 875（secondary 452 / convertible 301 / primary 122） | 相对准入 7 项≥5（年化 q60、calmar q60、sharpe q50、正收益 q45、mdd q75、vol q75、fee q85）+ 绝对地板 + formal_score≥55；严格 7 项≥5 仅诊断 | mdd/vol 取 q75 为上限 | formal_score | 中期（增强久期） | **0**（12） |
| core 核心 | 正式池按排序分集中 50 名，只收稳定风格与大额份额，不充数；engine L1997-2055、docs L236 | 家族折叠后池 | 只收 pure/short/credit/rate/index（增强 0、转债 0）；份额≥2 亿；经理现任≥730 天；is_full_3y | 风格 cap short≤10/credit≤6/rate≤4/index≤6；公司≤2 | rank_score | 中期 | **38**（47） |
| core10 精选10 | 在正式候选池上做相关性分散选样（本轮结果 10/10 全部落在 core 内），控制组合有效 bet；engine L2057-2121、CORE10_* | 家族折叠后池 | 同上 + 硬拒 max_corr>0.85；风格 cap short≤2/credit≤2/rate≤1/index≤1 | 相关性惩罚 50×max_corr；有效 bet 目标 1.8（实测 1.582，已标 downgraded） | rank_score−50·max_corr | 中期 | **10**（10） |
| long 长期 | 影子榜：用 5 年证据长度选 20 只，不占正式配额；engine L2028-2054、docs L239 | 家族折叠后池 | 3y 完整 + 5y 覆盖≥60% + 5y 年化非空 + 份额≥2 亿 + 经理≥730 且覆盖 3y≥80% | 同上 cap | long_score=0.6·long_formal+0.4·long_core | 24 月+ | **0**（20） |
| watch 观察 | 质量达标但当前不可申购，提示「想买买不到」；docs L63 | L2 1302 | L1–L5.5 全过 + buyable_state≠confirmed_yes；质量分门槛 | 无 | rank_score | 事件驱动 | **63**（108） |
| locked 受限 | 持有期>90 天或定开，提示流动性约束；docs L64、engine base_gate L3 | L3 431 | L1–L5.5 全过 + 锁定期>90d/periodic_open/closed | 锁定期上限 90d 判据 | rank_score | 受锁定期约束 | **7**（11） |
| rookie 新锐 | 1–3 年新基金单列，不进正式榜；ROOKIE_*、docs L124-127 | history 365–1095 天 | 新锐分≥60、数据质量≥70，CSV 标注 gates_skipped | 无（仅观察） | rank_score | 12 月观察 | **30**（30） |

### A2. 各榜排除原因 top5（screen_decision / board_trim_json，run a6bbca）

| 榜 | 排除原因（计数） |
|---|---|
| stable | 前置关卡：composite:below_min 1997、buyable_confirmed_no 1302、sharpe 1286、annual_1y 1204、calmar 962；榜内折叠：family_rep_lost 21、company_cap 28（board_trim_json 仅记 stable） |
| enhanced | positive:missing **875（100%）**、strict_overlay:below_min 811、sharpe 690、calmar 681、formal_score 586 |
| core | 相对 L9 池 105：经理现任<730 天 **29**、份额<2 亿 **13**、风格 cap 与家族/公司折叠 **25**（short 池 30→10、credit 23→6） |
| core10 | 从正式候选池取 10（本轮 10/10 与 core 重合）：风格 cap（short≤2/credit≤2/rate≤1）+ high_corr + family_cap；**拒绝明细未落库**（engine L2063 设计了留痕，但无持久化） |
| long | long_5y_coverage **105/105**（coverage_ratio_5y 全为 0）、long_5y_annual_missing 105/105 |
| watch | buyable_confirmed_no 1302（质量达标才入，池 63/150 未满） |
| locked | locked_180d 212、locked_365d 80、locked_120d 79、lockup_periodic_open 35（池 7/60） |
| rookie | 前置：share_scale<0.50 687、scale 分层 656/252/242；新锐池 30/30 已满额（quota 驱动） |

## B. 阈值可复现（F-48）

| 角色 | 基金 | 关卡 | 逐项判定 | 结论 |
|---|---|---|---|---|
| 通过 | 013492 bond_short（stable rank1） | 固定线 + 动态 exit 档（在任滞回，style_n=620） | 固定：composite 79.1865/62、annual 2.2461/2.0、sharpe 3.1643/0.8、calmar 20.0(封顶)/2.8、nonneg 92.5311/70、mdd 0.0006/0.02、vol 0.00192/0.06、fee 0.29/0.90 全过；动态 exit：composite 57.0、annual 1.5、sharpe 0.9、sortino 1.171307、calmar 8.272642、nonneg 86.381743、fee≤0.68 → 6/6 维通过 | 过 |
| 固定线拦下 | 018137 bond_index | L6C | composite **61.8883 < 62.0**（差 0.1117）；annual 3.1461、sharpe 2.9238、calmar 16.5683、nonneg 74.6888、mdd 0.001899、vol 0.005151、fee 0.25、3y 完整、scale_pit 全过 | 只因复合分 0.11 分被砍；同型（只差 composite 且 55.3–62 区间）共 **134** 只 |
| 动态线拦下 | 004020 bond_pure | L7（固定线全过） | 动态 enter 档 style_n=964：composite 62.3676≥62 过；annual 2.5982 < **2.9648**、sharpe 1.8544 < **1.866241** 失败；sortino/calmar/nonneg/fee 通过 → dimensions_passed **4 < 5** | k=5/6 规则挡下，属设计内 |

### B1. q70=55.3053 与 composite_floor=62.0 并存：谁生效

- **floor 62.0 生效**。engine.py L790：composite_min = max(FIXED.composite_min, comp_q)，动态分位只作下限保护（floor），不是独立门槛。
- 当前批次重算：母体 = 通过 L1–L5.5 且非增强风格 **n=2202**，winsor 5/95 后 composite **q70 = 50.6134**（q55 = 44.9968）。分风格 q70_raw：bond_pure 50.1493(964)、bond_short 52.7744(620)、bond_index 46.8621(302)、bond_credit 55.3862(220)、bond_rate 48.9983(96) —— 全部低于 62。
- 冻结表 6 个 scope 的 composite_min enter 全部 = **62.0**、exit = 57.0，即 max(62, q70)=62。
- 审计报告 audit_report.md:388 的 55.3053 是 **run 20261110T073216-screen-98a7b9**（母体 n=2000，重算 55.3054）的历史值，不是本批次数。
- 业务含义：**动态层在复合分维度只做下限保护，当前完全无选择性**；binding 只发生在其余 6 维（本轮 fixed_pass 被挡 7 只：annual 5、sharpe 4、nonneg 2、fee 2、calmar 1、k 不足 7）。历史对照：batch 2026-11-01 系列 composite_min enter 69.96/69.93，那几批次动态线真的绑；11-02 起被钳到 60.0，当前钳在 62。
- 边界：固定线已在 L6C 砍掉 composite<62 的人，动态层永远看不到他们，故「动态分位是否提高选择性」在当前设计下只对 62 以上人群有意义。

### B2. 冻结批次与可复现缺口

| 项 | 值 |
|---|---|
| batch_id | daily-2026-12-08-v11（anchor 2026-12-08；前版 daily-2026-12-07-v11 anchor 2026-12-04） |
| config_hash | abad5e6704bd73f61e83f1c08fb96bb0a2339076d77bd75fd1cc882292956200 |
| 冻结 | frozen_at 2026-12-08T23:05:44+08:00、status frozen、baseline_run_id 20261204T213226-screen-238bb0 |
| 阈值落库 | screen_threshold 42 行（6 scope × 7 metric，enter/exit/n/quantile） |
| 产物 | /app/var/freeze/20261209T073753-screen-a6bbca/manifest.json：inputs_sha256 99535b62…d05d7f、pit_sha256 5d4e3fe5…3b2a、rows/pit_rows 8206 |

**还缺的字段（缺则无法只靠库复现阈值）**：
1. q70 原始值 / winsor 边界 / 母体 code 清单：dynamic_binding.json 里 composite_q70_raw=null、composite_floor=null，只能按 L1–L5.5 规则重算母体。
2. metadata 未落库：thresholds.py METADATA_THRESHOLD_KEYS 定义了 n/composite_q70_raw/composite_floor/dynamic_inactive/style_floor，但 freeze_thresholds 只写 scope/metric/enter/exit/n/quantile；本轮 threshold_availability.metadata_present 仅 ["n"]。
3. dynamic_inactive 误报：冻结路径下写 false，实际 6 个 scope 全为 inactive（q70<62）。
4. 风格 fallback 标记、exit band delta（fee +0.08、其余 −delta）未落库。
5. core10 相关性拒绝（high_corr）、风格 cap 拒绝未落库，无法解释「为什么是这 10 只」。

## C. 榜单重合与冗余（run a6bbca，screen_pick）

| 榜（n） | stable 56 | enhanced 0 | core 38 | core10 10 | long 0 | watch 63 | locked 7 | rookie 30 |
|---|---|---|---|---|---|---|---|---|
| stable 56 | — | 0 | **31** / .492 | **10** / .179 | 0 | 0 | 0 | 0 |
| enhanced 0 | 0 | — | 0 | 0 | 0 | 0 | 0 | 0 |
| core 38 | 31 / .492 | 0 | — | **10** / .263 | 0 | 0 | 0 | 0 |
| core10 10 | 10 / .179 | 0 | 10 / .263 | — | 0 | 0 | 0 | 0 |
| long 0 | 0 | 0 | 0 | 0 | — | 0 | 0 | 0 |
| watch 63 | 0 | 0 | 0 | 0 | 0 | — | 0 | 0 |
| locked 7 | 0 | 0 | 0 | 0 | 0 | 0 | — | 0 |
| rookie 30 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | — |

（格式：交集数量 / Jaccard；跨榜全 0，因 watch/locked/rookie 与正式榜准入互斥，enhanced/long 本轮为空集。）

- **core10 ⊆ core 成立（10/10）**；**core ⊆ stable 不成立**：core 独有 7 只（005531、006596、006870、006980、008211、017305、019954），stable 独有 25 只。原因有据：stable 额外受公司上限 2（砍 28）与家族折叠（砍 21），core 走同一家族折叠但公司上限按 core 池独立计，故能收进被 stable 公司上限挤掉的成员。
- **完全重复的排序键**：stable / core / core10 / watch / locked / rookie 六榜都用 rank_score（ADR-062：0.85·composite + 0.15·return_6m 分位），排序完全同序；long 用 long_score、enhanced 用 formal_score（本轮空）。
- 风格构成：stable pure28/credit8/short16/rate2/index2；core pure21/credit6/short10/rate1；core10 pure6/credit2/short2；watch pure40/credit18/short2/index3；locked pure4/short2/credit1；rookie pure12/short10/index4/credit3/rate1。

**设计意图 vs 冗余**：
- 设计意图：core10⊂core（集中展示，减小组合相关性，docs L236/256）；watch/locked 与正式榜零交集（可投性与流动性正交分流，docs L63-64）；rookie 与正式榜零交集（1–3 年样本隔离，docs L124-127）。
- 冗余：stable∩core 31 只（Jaccard 0.492）且两榜同一排序键 —— 同一批人在两个榜以同一顺序出现，差额只来自公司上限与家族折叠，用户无法从榜单名判断该看哪个；core 38 vs quota 50 空缺 12 席，说明 cap 与折叠后没有补位（文档 L250-258 表述「折叠掉的名额由后面的基金补位」，实现上 cap 挡住的 short/credit 无法补，pure 池已被折叠吃完）。

## D. F-49 结论（10 条）

1. **stable**：目标清晰（正式可持有名单），实现与文档一致；但有效性证据只有 rank 对前瞻年化 IC +0.011（docs L371-376），只支持「合格风险过滤器」，不支持「alpha」。
2. **enhanced**：目标清晰（同业相对准入），实现此刻完全失效 —— 本轮 metric_json 中 positive_ratio_pct 出现 **0/8206** 行，875 只候选 100% positive:missing，榜单必然 0；这是数据管道断裂，不是策略结论。
3. **long**：同理 —— 本轮输入只有 90/365/1095 三窗，coverage_ratio_5y 全 0、has_5y_annual 全 false，105 只 L9 通过者 0 只合格；上一 run（20261204）输入含 7/30/90/180/365/730/1095/1460/1825 且 long=20，说明是加载口径退化。
4. **core**：目标清晰、实现一致（2 亿/经理 2 年/3y 完整/风格 cap），但 cap 后不补位导致 38<50；扣掉的 67 只里 29 只经理现任不足 730 天、13 只份额<2 亿、25 只被 cap 与折叠挤掉，符合「不降级充数」。
5. **core10**：方法清晰（相关性分散），实现留了 trace 设计却没有落库，无法解释这 10 只；有效 bet 1.582 < 目标 1.8，已标 downgraded，符合文档要求不宣称分散化。
6. **watch/locked**：目标清晰且与正式榜正交；watch 63/150 未满、locked 7/60 未满，属池子约束，但缺「为什么不到配额」的用户侧说明。
7. **rookie**：与正式榜隔离正确；30/30 满额是配额驱动（新锐分≥60 门槛），存在「按名额凑」风险，文档允许不凑满但实现按 quota 截断。
8. **排序键同质**：六榜同用 rank_score → 同序不同池，用户看不出「稳健 vs 核心」的排序理由差异；榜名承担了本该由排序键表达的语义。
9. **重合**：core10⊂core 成立；core⊄stable（7 只独有）源于 stable 的公司上限；stable∩core 31（0.492）为冗余，两榜高度重复且同键。
10. **有效性**：core10 相对 formal 池年化超额 0.2926%（95% CI −0.0038–0.5601），DSR 0.660（n_trials=256），不能拒绝无技能；各榜应统一标注「候选池生成器 / 观察」，不得作为收益证明。

**最需要改的 3 处（按对用户决策的影响排序）**
1. **metric 输入口径（P0）**：补齐 1825/1460/730 窗口与 positive_ratio_pct，并在加载缺失时让榜单「不发布 / 明确空缺原因」，而不是静默产出 enhanced=0、long=0。当前已连续 3 个 run（8d1097、a6bbca、4f437f）同款三窗输入。
2. **阈值与选样证据落库（P0）**：dynamic_binding.json 写 composite_q70_raw / composite_floor / dynamic_inactive（现误报 false）/ style_floor / 母体 n 与 code 清单 / winsor 参数；core10 的 high_corr 与风格 cap 拒绝落库。否则 F-48 每次都要靠重算，且无法向用户解释。
3. **榜间差异化与去重（P1）**：stable 与 core 同键同池、重合 49%，应或合并为「正式池 + 集中精选」两层、或给 stable 换成 formal_score/稳定性键；同时把「为什么这只在 A 榜不在 B 榜」写成每只基金的可解释字段（docs 10.4 要求）。
