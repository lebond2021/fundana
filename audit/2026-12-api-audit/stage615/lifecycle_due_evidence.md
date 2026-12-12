# F-83 生命周期/到期分母语义取证（Stage 6.15 §4.2）

- 生成日期：2026-12-12　仓库：C:/Users/nick/Documents/fund/fund
- 方式：仓库代码静态取证 + 生产只读探针（docker exec -i fundana-api python -，sqlite3 mode=ro，全 SELECT）
- 结构化数据：[lifecycle_due_evidence.json](lifecycle_due_evidence.json)
- 只读保证：未写生产库、未改代码、未 commit、未建容器/卷/迁移

## 结论（先给）

1. **not_before 与『成立日』无关。** 它是『本轮候选有效净值日的下界』（已发布 publication 的 nav_as_of），属发布口径 PIT 防回退，不参与到期分母。位置：fundana/universe.py:260-282、fundana/runcontext.py:185-208。
2. **30 天宽限是『入到期分母的最早时间』，不是成立日。** fundana/navcadence.py:126-127 用 `(as_of - first_seen).days <= 30` → first_seen+30 当天仍 LIFECYCLE_PENDING，**第 31 天才进分母**；fundana/universe.py:145-148 注释明写 first_seen 只做分母稳定缓冲，不得用来推断成立日/应披露日。90 天同理（navcadence.py:121-125，estab+90）。
3. **D-70 不成立：UNKNOWN + NO_VENDOR_NAV_SERIES 根本没有被排除出到期分母。** 该状态只在 fundana/lifecycle_state.py:105-117 产生，写库在 133-143，唯一读方是 151-157 的 maturing_unknown（注释：不自动改分母）；coverage_policy / universe / navcadence 全仓 grep 无 fund_lifecycle_state 引用。实测 S230 在 2027-01-08 到期 230/230。真实缺陷方向相反：**238 只的成立日只存在于 fls，从未进入 classify，90 天成立宽限对它们完全失效**（S238 到期 12-11 为 0 → 01-08 为 238）。
4. **『2027-01-07 悬崖 = 224 只』被推翻。** 实测日期是 **2027-01-08**（01-07 增量 0、01-08 增量 +251），数量 **251**（全部 first_seen=2026-12-08），不是 224。224 是 stage68 的算术投影（319 只 unknown 中 224 只缓冲在 01-07 到期），库内不可复现。但『2027 年 1 月上旬有到期分母台阶』这个结论成立，且比原估计更大。
5. **29 只不是『被过滤』，是 jbgk 快照未命中。** 26 T + 1 A + 1 C + 1 H，25/29 从无净值，fund 与 fls 的 estab 双空，28/29 从未在任何 jbgk 快照出现 → 持久采集缺口，不是类型或生命周期过滤。
6. **未来成立日共 24 只（不是 19）**：12-15 两只、12-21 一只、12-31 两只、2027-01-01 十九只；全部无净值、fund.estab_date 为 NULL、来源全为 src_jbgk_profile、due_from 全为 null。其中 19 只 2027-01-01 **高度疑似供应商占位值**（元旦非交易日、跨 7 家管理人同日、全 T 份额、零净值、只有一期快照）。

## 1. not_before / 宽限期：位置与语义

| 名字 | 位置 | 实际语义 | 是否成立日 | 是否影响到期分母 |
|---|---|---|---|---|
| not_before | universe.py:260-282 `_effective`；runcontext.py:185-208 | 已发布 publication 的 nav_as_of，逐日过滤 `str(r.date) < not_before` | 否 | 否（只影响『有效覆盖日』的选取） |
| grace 30 天 | navcadence.py:126-127 | first_seen+30 内 → LIFECYCLE_PENDING/newly_discovered | 否 | **是：第 31 天进分母** |
| grace 90 天 | navcadence.py:121-125 | estab+90 内 → LIFECYCLE_PENDING/within_grace | 否（用成立日做宽限起点） | 是：estab+91 进分母 |
| pool grace | universe.py:155-158 | estab 在 grace 内 → 仍 included（grace_new_fund/POOL_PENDING） | 否 | 否（池内宽限，不改分母） |

关键代码（逐字）：

- navcadence.py:121-128：
  `if n < min_obs:` → `if estab_d and (as_of_d - estab_d).days <= grace_days:` → `within_grace`；`elif seen_d and (as_of_d - seen_d).days <= new_fund_days:` → `newly_discovered`；否则 `reason=insufficient_history`（class 保持 UNKNOWN_SCHEDULE）。
- coverage_policy.py:178-179：`DUE_ALWAYS=(IRREGULAR, UNKNOWN_SCHEDULE)`、`NOT_DUE_CLASSES=(LIFECYCLE_PENDING,)` → 只有 LIFECYCLE_PENDING 被挡在分母外。
- 真正把成立日当成立日用的只有两处，且都只读 fund.estab_date：lifecycle_state.py:96-97（estab > as_of → NOT_EFFECTIVE）、universe.py:143-144（estab > business_date → 排除出池 not_yet_effective）。

**estab_source 的真实含义**：只是溯源标记，不改变任何判定。lifecycle_state.py:75-79 `estab = fund.estab_date or jbgk_estab.get(fcode)`，取 jbgk 时 estab_source=src_jbgk_profile。库内分布：fund.estab_date 8529 / src_jbgk_profile 238，**不存在 pingzhong 来源**。

**顺带纠一个字段误读**：evidence.due_from 不是『最早入分母日』，而是『下一次应披露日』= last_nav + obs_freq_days（lifecycle_state.py:126-129）。分布上 7178 只是 2026-12-12（= last_nav 12-11 + 1 天），24 只未来成立日全为 null。

## 2. D-70 核对：渠道空数据是否被当成『无需披露』

状态定义（lifecycle_state.py:105-117）：有成立日、无 first_nav → `lifecycle=UNKNOWN`、`note=established_without_any_nav`、`availability=NO_VENDOR_NAV_SERIES`。

**它进不进分母？** 不进——但也从来不是它在起作用：

- 写：lifecycle_state.py:133-143（INSERT ... ON CONFLICT fund_lifecycle_state）
- 读：只有 lifecycle_state.py:151-157 `maturing_unknown`，注释原文『不自动改分母』
- coverage_policy.py / universe.py / navcadence.py **完全不读**该表（全仓 grep 无引用）；分母只由 universe.classify + navcadence.classify 决定，二者读 fund.estab_date / first_seen_date（navcadence.py:315-328 load_meta 只 SELECT fund.estab_date/first_seen_date/fund_status/type_text）。

实测（生产口径，每日 build_pools(d)+as_of=d）：

| 集合 | 2026-12-11 in_pool | 2026-12-11 due | 2027-01-08 due | 说明 |
|---|---|---|---|---|
| S230（UNKNOWN+NO_VENDOR） | 254/254 | 39（全 unknown_schedule 保守计入） | 230/230 | 30 天后无条件进分母 |
| S24（NOT_EFFECTIVE） | 24/24 | 0（24 只 newly_discovered） | 24/24 | fls 的 NOT_EFFECTIVE 未被 pool 采纳 |

→ **结论：不违反『渠道空数据不是无需披露的证据』**。代码方向是保守的：照样进池、照样计缺口。D-70 提的那个风险在代码里不存在。

**真正需要修的是反向的两个错误**：

| 错误 | 现象 | 证据 | 接线点 |
|---|---|---|---|
| 应宽限而未宽限 | 238 只有成立日却一天宽限都没享受，01-08 一天全进分母 | S238 due：12-11 = 0 → 01-08 = 238 | navcadence.py:121-125 未拿到 fls 的 estab |
| 应排除而未排除 | 24 只未来成立日仍在池内，01-08 计入到期 | S24 in_pool 24/24、01-08 due 24/24 | universe.py:143-144 读 fund.estab_date（这 24 只为 NULL） |

反事实（把 fls.estab 喂给 classify）：01-08 due 8726→8488（−238），悬崖推后到 2027-03-01（estab 2026-12-08 + 90）。注意只接一处会得到半套语义：只接 universe 则 24 只出池但不再被统计；只接 navcadence 则它们留池但当期不计到期。

## 3. 集合对账：314/224/221 vs 285/29/238/47 vs 72/230/24

| 集合 | 定义 | distinct code |
|---|---|---|
| S314 | stage614 _codes314.txt，本轮 bond 类型 unknown 全集 | 314 |
| S285 | S314 ∩ src_jbgk_profile@2026-12-11 | 285 |
| S29 | S314 − S285（该快照未采到 profile） | 29 |
| S238 | S314 ∩ fls.estab_date 非空（= S285 中 238） | 238 |
| S47 | S285 − S238（采到 profile 但未解析出成立日） | 47 |
| S72 | fls UNKNOWN + NOT_CHECKED | 72 |
| S230 | fls UNKNOWN + NO_VENDOR_NAV_SERIES | 230 |
| S24 | fls NOT_EFFECTIVE | 24 |
| S221 | S314 ∩ 12-10 前从无净值（stage613 的 221） | 221 |
| S326 | 全库从未有净值 | 326 |
| S224 | stage68 投影值（非实测） | 224 |

**两两交集**：

| A ∩ B | n | | A ∩ B | n |
|---|---|---|---|---|
| S314∩S285 | 285 | | S285∩S72 | 47 |
| S314∩S29 | 29 | | S29∩S72 | 25 |
| S314∩S238 | 238 | | S238∩S230 | 190 |
| S314∩S72 | 72 | | S238∩S24 | 24 |
| S314∩S230 | 190 | | S230∩S24 | 0 |
| S314∩S24 | 24 | | S72∩S230 | 0 |
| S314∩S221 | 221 | | S72∩S24 | 0 |
| S29∩S326 | 25 | | S314∩S326 | 286 |

**恒等式全部闭合**：238+47=285=314−29；47+25=72；190+24=214（S238 落在两个无净值状态内），238−214=24 只有成立日且已有净值；S29 = 25 只从无净值 + 4 只有净值；314−286=28 只已转为有净值。

**旧口径与新口径的关系**：285=238+47、314=285+29 是同维度（元数据可得性）的拆分；221 是净值维度，**不能与 238/47 相减**。旧口径 314/221 仍成立（PIT 口径 12-10 复算 = 221），224 不成立（见第 5 节）。

### 29 只到底是什么、过滤得对不对

| 维度 | 结果 |
|---|---|
| 份额后缀 | T 26、A 1、C 1、H 1 |
| first_seen | 2026-12-08 26 只、2026-12-02 2 只（032227/032417）、2026-10-31 1 只（960034） |
| 净值 | 25 只从无净值，4 只有净值 |
| 成立日 | fund.estab_date 与 fls.estab_date 双空 → 落入 NOT_CHECKED |
| jbgk 历史 | 28/29 从未在任何快照出现；仅 960034 在更早日期出现过一次 |
| 过滤依据 | **不是类型**（314 全在 select_codes(bond) 内）、**不是生命周期**，是 src_jbgk_profile@2026-12-11 快照 join 未命中 |

**判断：记为采集缺口，不应表述为『被过滤』。** 三点理由：这 29 只正是最需要成立日的新 T 份额（26 只 first_seen 12-08）；缺口把『有成立日』的可得上限压到 285，238 不是真实上限；分母侧它们仍以 unknown_lifecycle 进池（universe.py:149-154），不抬高门槛，但 90 天宽限接线后仍有 29 只无宽限可用。

29 只全名单：032220 鹏扬利泽债券T、032224 平安利率债T、032227 华泰柏瑞稳健收益债券T、032228 鹏扬添利增强债券T、032234 鹏扬稳利债券T、032241 博时稳定价值债券T、032242 中信建投景和中短债T、032244 鹏扬中证同业存单AAA指数7天持有T、032251 鹏扬永利90天持有债券T、032281 上银中债1-3年农发行债券指数T、032282 上银慧添利债券T、032321 平安惠铭纯债T、032325 上银慧安添益债券A、032326 上银慧安添益债券C、032347 中银添利债券发起T、032354 东方臻裕债券T、032355 中银中高等级债券T、032373 中银信用增利债券(LOF)T、032374 中银纯债债券T、032376 上银中债5-10年国开行债券指数T、032387 海富通利率债债券T、032402 中信建投稳祥T、032417 华泰柏瑞稳本增利债券T、032418 海富通稳固收益债券T、032429 平安中短债债券T、032430 东方臻宝纯债债券T、032437 海富通瑞丰债券T、032444 海富通纯债债券T、960034 国投瑞银稳定增利债券H。

## 4. 未来成立日期（estab_date > 2026-12-12）

三源核对：fund.estab_date **0 只**；fund_lifecycle_state **24 只**；src_jbgk_profile **24 只**（与 fls 完全一致，每只仅 1 行、business_date 全为 2026-12-11）。24 只全部：first_seen 2026-12-08、fund.estab_date NULL、estab_source=src_jbgk_profile、due_from=null、nav_rows=0、lifecycle=NOT_EFFECTIVE、availability=NO_VENDOR_NAV_SERIES。

| # | code | 名称 | estab_date | 有净值 | 判断 |
|---|---|---|---|---|---|
| 1 | 031819 | 海富通瑞合纯债T | 2026-12-15 | 0 | 可能真实（工作日生效） |
| 2 | 032212 | 海富通中短债T | 2026-12-15 | 0 | 可能真实（工作日生效） |
| 3 | 031940 | 安信聚利增强债券T | 2026-12-21 | 0 | 可能真实（工作日生效） |
| 4 | 031407 | 博道和祥多元稳健债券T | 2026-12-31 | 0 | 可能真实（工作日生效） |
| 5 | 031846 | 国金惠盈纯债T | 2026-12-31 | 0 | 可能真实（工作日生效） |
| 6 | 031128 | 大摩优质信价纯债T | 2027-01-01 | 0 | 疑似占位值 |
| 7 | 031215 | 金鹰元丰债券T | 2027-01-01 | 0 | 疑似占位值 |
| 8 | 031234 | 东海祥苏短债T | 2027-01-01 | 0 | 疑似占位值 |
| 9 | 031238 | 大摩灵动优选债券T | 2027-01-01 | 0 | 疑似占位值 |
| 10 | 031279 | 金鹰添瑞中短债T | 2027-01-01 | 0 | 疑似占位值 |
| 11 | 031391 | 金鹰恒润债券发起式T | 2027-01-01 | 0 | 疑似占位值 |
| 12 | 031402 | 大摩添悦债券T | 2027-01-01 | 0 | 疑似占位值 |
| 13 | 031449 | 金鹰添祥中短债T | 2027-01-01 | 0 | 疑似占位值 |
| 14 | 031748 | 安信尊享纯债T | 2027-01-01 | 0 | 疑似占位值 |
| 15 | 031759 | 安信尊享添益债券T | 2027-01-01 | 0 | 疑似占位值 |
| 16 | 031770 | 安信鑫日享中短债T | 2027-01-01 | 0 | 疑似占位值 |
| 17 | 031780 | 安信恒鑫增强债券T | 2027-01-01 | 0 | 疑似占位值 |
| 18 | 031820 | 安信目标收益债券T | 2027-01-01 | 0 | 疑似占位值 |
| 19 | 031887 | 安信长鑫增强债券T | 2027-01-01 | 0 | 疑似占位值 |
| 20 | 031928 | 安信永鑫增强债券T | 2027-01-01 | 0 | 疑似占位值 |
| 21 | 031952 | 安信尊享添利利率债T | 2027-01-01 | 0 | 疑似占位值 |
| 22 | 031972 | 安信中证同业存单AAA指数7天持有T | 2027-01-01 | 0 | 疑似占位值 |
| 23 | 031992 | 安信宝利债券(LOF)T | 2027-01-01 | 0 | 疑似占位值 |
| 24 | 032168 | 中信建投景荣债券T | 2027-01-01 | 0 | 疑似占位值 |

**判断依据**：

- 19 只 2027-01-01 全部落在元旦法定假日（非交易日），跨 7 家管理人（大摩/金鹰/安信/东海/中信建投等）同日、全为 T 份额、零净值、只有一期快照 → **供应商占位值的特征齐备**，标 unknown，不得当真实生效日使用。
- 5 只 12-15/12-21/12-31 落在工作日，与『新 T 份额待成立』一致，可暂按真实未来生效处理（仍缺第二期快照佐证）。
- 无论真伪，这 24 只当前都在池内并将在 2027-01-08 计入到期分母（实测 24/24 due），因为它们只存在于 fls 而 pool 读 fund.estab_date。

## 5. 悬崖重算：分母在 2026-12-11 / 2027-01-01 / 2027-01-07 之后

口径：**每日 build_pools(d) + as_of=d**（生产口径）。不用『冻结池只移 as_of』，因为 universe.py:115-116 的 nav_on_date 绑定 business_date，冻结池会让分子失真（12-10 真实净值只有 7770 行，冻结池却报 8111）。

| as_of | pool | due | due_cov | due% | full% | Δdue | Δ 归属 |
|---|---|---|---|---|---|---|---|
| 2026-12-10 | 8742 | 7933 | 7721 | 97.33 | 88.88 | — | — |
| 2026-12-11 | 8742 | 8374 | 8020 | 95.77 | 92.78 | +441 | first_seen 10-31 全部（周五周更） |
| 2026-12-31 | 8742 | 8414 | — | — | — | +40 | 多批混合（10-31/11-16…11-27），观测点数跨 min_obs |
| 2027-01-01 | 8742 | 8429 | — | — | — | +15 | first_seen 12-01 |
| 2027-01-06 | 8742 | 8473 | — | — | — | +44 | first_seen 12-02 |
| 2027-01-07 | 8742 | 8473 | — | — | — | **0** | 无（first_seen+30 当天仍 pending） |
| 2027-01-08 | 8742 | **8724** | — | — | — | **+251** | first_seen 12-08 全部 |
| 2027-03-01 | 8742 | 8723 | — | — | — | −1 | 1 只出池（未逐只核实） |

未来日的 due_cov 记 — 是构造性的：当天净值尚不存在，只有分母可测。12-10 复现 stage613（7932/7720/97.33%），差 1 只。

### 224 是否被推翻：是

| 项 | 原说法（stage68） | 实测 |
|---|---|---|
| 日期 | 2027-01-07 | **2027-01-08** |
| 数量 | 224 | **251** |
| 依据 | 319 只 unknown 中 224 只 30 天缓冲到期（算术投影） | 逐日 due 增量：01-07 = 0、01-08 = +251，增量成员 first_seen 全为 2026-12-08 |

证据链：

1. navcadence.py:126-127 用 `<=`，first_seen 2026-12-08 + 30 = 2027-01-07 当天仍 LIFECYCLE_PENDING，**第 31 天（01-08）才进分母** —— 实测增量与之一致（01-07 为 0）。
2. 224 的出处是 fund/audit/2026-12-api-audit/stage68/coverage_policy_evidence.md:11 与 :154（『319 只从未有净值的 unknown_lifecycle 里 224 只的 30 天缓冲在 2027-01-07 到期』，表行 `2027-01-07 | 224 | 7774/8214 = 94.64%`）；stage613/f83_cliff.md:111 与 stage612/lifecycle_intersect.md:32 均已注明它是投影/历史时点值。
3. 库内无任何字段能筛出 224：全库零净值 326、S29∩zero 25、|S29∪zero| 330，均不等于 224。

**保留下来的结论**：2027 年 1 月上旬确实存在到期分母台阶，规模比 224 更大（+251，占 8724 的 2.9%），只是日期后移一天。

### 覆盖率后果：悬崖不是『从通过变失败』

- 12-11 实测 due_cov 8020/8374 = **95.77% < 97%**，当日已 blocked_by=due_coverage_below_97 —— 在悬崖到来之前门禁就已不达标。
- 主因是**周历效应**而非生命周期：12-04（周五）8099/8021 = 99.04% 通过；12-11（周五）weekly_due 465、weekly_due_cov 442，分母被周更抬高约 460 而分子未同步。12-10（周四）weekly_due 只有 5。
- 01-08 情景推算（非实测）：若 251 只仍无净值、其余分子不变，8111/8724 = **92.97%**，低于 97% 约 4pp。
- 12-10 的 97.33% 只剩 0.33pp 余量（约 26 只），任何一批到期都会击穿，这是比悬崖更近的风险。

## 6. 不确定项（unknown，未推断成事实）

1. 19 只 2027-01-01 的真实性：jbgk 只有 2026-12-11 一期，无法跨期验证；需第二期快照或基金公司公告。
2. 2027-03-01 due 8723（比 01-08 少 1）的成员与原因未逐只核实。
3. 01-08 的 due_cov 无法实测（未来净值不存在），92.97% 是情景推算。
4. 12-31 的 +40 归因来自冻结池口径（probe_h_615.py），与生产口径 due 差 1 只（8414 vs 8415）。

## 7. 证据文件

- [lifecycle_due_evidence.json](lifecycle_due_evidence.json)　结构化结论与全部数字
- [probe_sets_a_615.py](probe_sets_a_615.py)　集合大小与来源缺口（S314/S285/S238/S47/S72/S230/S24）
- [probe_314_split_615.py](probe_314_split_615.py)　314 的 PIT 拆分（221/286/zero_nav）
- [probe_cliff_b_615.py](probe_cliff_b_615.py)　冻结池逐日分母（首次暴露口径污染）
- [probe_future_c_615.py](probe_future_c_615.py)　未来成立日三源核对
- [probe_29_d_615.py](probe_29_d_615.py)　29 只构成与 jbgk 全历史命中
- [probe_flip_e_615.py](probe_flip_e_615.py)　到期翻转逐日增量与 first_seen 归因
- [probe_f_615.py](probe_f_615.py)　周历、宽限语义、unproven 口径
- [probe_h_615.py](probe_h_615.py)　冻结池全表 + 反事实（fls.estab 接线）
- [probe_i_615.py](probe_i_615.py)　**生产口径逐日表（第 5 节数字来源）**
- [probe_j_615.py](probe_j_615.py)　周历效应与 29 只名单
- [probe_k_615.py](probe_k_615.py)　未来净值行数、成立月分布
- [probe_l_615.py](probe_l_615.py)　estab_source / due_from 分布
- [probe_m_615.py](probe_m_615.py)　lifecycle × availability × disclosure 交叉表
- [_raw_l.json](_raw_l.json)　probe_l 原始输出
