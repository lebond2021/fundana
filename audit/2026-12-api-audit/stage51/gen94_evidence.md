# Gen 94 归因纠正取证（stage51）

**取证对象**：A = 早间失败轮 20261208T073224-screen-75f289（daily 20261208T073001-daily-ab8b5c failed）
　　　　　B = 真正 Gen 94 成功轮 20261208T132728-screen-4553f3（daily 20261208T132458-daily-d710f9 success）

**只读声明**：全程未写库、未改仓库代码。所有查询走
`docker exec -i fundana-api python - < audit/2026-12-api-audit/stage51/gen94_probe_*.py`，
脚本内 `sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)`。
生产镜像 fundana:1.0.1，schema 最高迁移 0045_run_context_screen_link.sql（applied_at 2026-12-08T13:24:19+08:00）。

**标注约定**：【实测】= 查询/读文件直接得到；【推断】= 按代码语义由实测数据推导，未在生产库上真跑新版门禁。

**复现脚本**（均在 stage51/ 下）：
- gen94_probe_core.py —— screen_run / run / run_stage / publication / publication_attempt / revision 目录 / run_context / universe_scope / 表列存在性
- gen94_probe_freshness.py —— freshness_json 关键字段 / nav_cross_check 旧口径 / 指标覆盖池 / A 的 reason 与 lookahead 佐证
- gen94_probe_gate.py —— 生产版 publication_gate 逐条 check + 新版门禁各 check 的输入事实

---

## 一、两个 screen_run 全列差异

| 字段 | A 20261208T073224-screen-75f289 | B 20261208T132728-screen-4553f3 |
|---|---|---|
| profile | bond_v1 | bond_v1 |
| config_hash | abad5e67…56200 | abad5e67…56200（同） |
| code_version | 0.1.0 | 0.1.0 |
| formula_contract | fundana-risk-2026.11.6 | fundana-risk-2026.11.6 |
| screen_contract | screen-bond-v11-2026.12.7 | screen-bond-v11-2026.12.7 |
| business_date | 2026-12-08 | 2026-12-08 |
| batch_id | daily-2026-12-07-v11 | daily-2026-12-07-v11 |
| **universe_count** | **8759** | **8078** |
| **base_pass_count** | **0** | **3075** |
| **formal_count** | **0** | **160** |
| **l9_pass_count** | **0** | **160** |
| **locked_count** | **0** | **12** |
| **published_count** | **0** | **48** |
| status | done | done |
| created_at | 2026-12-08T07:32:26+08:00 | 2026-12-08T13:27:37+08:00 |
| **nav_as_of** | **2026-12-04** | **2026-12-07** |
| metric_as_of | 2026-12-07 | 2026-12-07 |
| ranking_profile / protocol_version | null / null | null / null |
| **freshness_json.status** | **blocked** | **ok** |
| freshness_json.as_of | 2026-12-04 | 2026-12-07 |
| freshness_json.nav.universe | 8770 | 8089 |
| freshness_json.nav.lag_days | 3 | 0 |
| freshness_json.metric.current_pct | 5.95 | 96.53 |
| **freshness_json.warnings** | nav_partial_latest, nav_behind_business_date, metric_not_current, metric_missing, **metric_lookahead** | nav_behind_business_date, metric_missing |
| **board_trim_json** | null | family_rep_lost 37（stable 32/enhanced 5）、company_cap 39（stable 39）、formal_target_trim 36（stable 36） |

对应 run 行【实测】：

| run_id | mode | 起止 | status | notes |
|---|---|---|---|---|
| 20261208T073001-daily-ab8b5c | daily | 07:30:01→07:32:30 | **failed** | **publish_guard_precheck** |
| 20261208T073224-screen-75f289 | screen | 07:32:24→07:32:30 | success | daily |
| 20261208T132458-daily-d710f9 | daily | 13:24:58→13:28:09 | success | types=bond force=True |
| 20261208T132728-screen-4553f3 | screen | 13:27:28→13:27:42 | success | daily |

A 轮 run_stage 全部阶段里只有 publish_precheck 失败，detail_json：
{"stage":"publish_precheck","ok":false,"problems":["as_of_mismatch: screen_run nav_as_of=2026-12-04 != as_of=2026-12-07"]}
B 轮 publish_precheck ok=true，counts={stable 36, enhanced 12, core 46, core10 10, long 20, watch 107, locked 12, rookie 30}，warnings=[]。

---

## 二、B 轮的 publication / attempt / revision 目录

publication【实测】：
```
publication_id   48069f312c1548bea388553e2815cfc2
run_id           20261208T132728-screen-4553f3
generation       94
created_at       2026-12-08T13:28:09+08:00
revision_path    runs/20261208T132728-screen-4553f3/revisions/48069f312c1548bea388553e2815cfc2
manifest_sha256  dbd95cbc9a50523f04a99c34e0b57ef945e81490537040707fed0a22d1b3788d
status           committed
nav_as_of        2026-12-07
metric_as_of     2026-12-07
```

publication_attempt【实测】：attempt_id=6，run 20261208T132458-daily-d710f9，13:27:42→13:28:09，status=committed，generation=94，revision_id=48069f…，stage=publish，detail=null。
**A 轮（ab8b5c）在 publication_attempt 中没有任何行** → 早间轮从未进入 publish 阶段。全库 attempt 共 6 行，detail 全为 null。

revision 目录【实测】（253 个文件 = manifest 252 条 + validated.json 自身；磁盘与 manifest 的差集只有 validated.json）：

```
revisions/48069f312c1548bea388553e2815cfc2/
  all_formal_candidates.csv 119553   bond_core.csv 68949       bond_core10.csv 16020
  bond_enhanced.csv 21581             bond_locked.csv 19880      bond_long.csv 34241
  bond_rookie.csv 35369               bond_stable.csv 57469      bond_watch.csv 166220
  decisions/ 224 files                diagnostics/ 16 files
  report.json 936840                  report.md 64434            summary.md 8158
  validated.json 59807
```

- **目录内没有 manifest.json，也没有 state.json**【实测】。所谓 manifest 就是 validated.json 的 `files` 数组（252 条，每条 path/sha256/size）；publication_state.json 在 /app/reports 根，内容 {generation 94, publication_id 48069f…, run_id 20261208T132728-screen-4553f3, revision_path …48069f…, schema_version 1, committed_at 2026-12-08T13:28:09+08:00, file_count 252}；/app/reports/.publication_current 软链指向同一目录；**pointer.json 不存在**。
- validated.json：schema_version 1、publication_id 48069f…、counts {stable 36, enhanced 12, core 46, core10 10, long 20, watch 107, locked 12, rookie 30}、files 252 条、gate {status warning, checks 34, blocks [], warnings [forward_not_ready, valuation_unavailable, dsr_skill]}。
- 门禁执行时 manifest 记的是 248 条（artifact_mismatch 原文「产物 248 个与 manifest 一致」），最终落盘 252 条：【推断】差 4 条是门禁之后才写入的报告类文件（report/summary 等），未逐条核对。

---

## 三、B 轮的 run_context 与 universe_scope

run_context 全库**仅 1 行**【实测】：

```
business_date 2026-12-07   run_id 20261208T132458-daily-d710f9
nav_as_of 2026-12-07       metric_as_of 2026-12-07
universe_size 8089         covered_on_as_of 7494        coverage_pct 92.64
universe_hash 30dc82c46792815900adb72839d2641c0bf4ffa5
type_codes bond            source universe_scope_v1
created_at 2026-12-08T13:25:04+08:00
screen_run_id 20261208T132728-screen-4553f3
```

universe_scope（business_date=2026-12-07）**9215 行**，全部 created_at=2026-12-08T13:25:03+08:00【实测】：

| reason | 行数 |
|---|---|
| included | 8088 |
| discovered_today | 514 |
| lifecycle_liquidated | 445 |
| no_nav_never | 139 |
| stale_no_nav | 28 |
| grace_new_fund | 1 |

对账：included 8088 + grace_new_fund 1 = **8089 = run_context.universe_size**（精确吻合）。
business_date=2026-12-08 的 universe_scope 行数 = **0**。

关键时序【实测】：迁移 0044/0045 的 applied_at 均为 2026-12-08T13:24:19+08:00，比 B 轮 daily 启动（13:24:58）早 39 秒；A 轮 07:30 运行时这套冻结池机制**尚不存在**——所以 A 只能用 fund 表口径（活跃 bond = 8770）算覆盖率。

---

## 四、B 轮 freshness_json 关键字段

【实测】status=ok，as_of=2026-12-07，business_date=2026-12-08

| 键 | 值 |
|---|---|
| nav.status | ok |
| nav.effective_date | **2026-12-07** |
| nav.effective_coverage_pct | **92.64** |
| nav.max_date / max_coverage_pct | 2026-12-07 / 92.64 |
| nav.universe | **8089** |
| nav.lag_days / business_lag_days | 0 / 1 |
| nav.as_of_frozen / recomputed_effective_date | true / 2026-12-07 |
| metric.status | ok |
| metric.current_pct / fresh_pct / missing_pct | **96.53** / 0.0 / 3.47 |
| metric.current / missing / denominator | 7494 / 269 / **7763** |
| metric.lookahead_rows | **0** |
| warnings | nav_behind_business_date, metric_missing |
| publication_ok / universe_source / frozen_as_of | true / run_context / 2026-12-07 |

by_date（池内分子/覆盖率）：12-07 7494/92.64%、12-04 7981/98.66%、12-03 7497/92.68%、12-02 7492/92.62%、12-01 7496/92.67%、11-30 7491/92.61%、11-27 7968/98.5%、11-26 7473/92.38%、11-25 7463/92.26%、11-24 7466/92.3%。
metric.by_end_date = [[2026-12-07, 7494]]。

覆盖池拆解【实测】：12-07 有 unit_nav 的活跃 bond = **7763**，其中有 12-07 指标 = **7494**，无 = **269** —— 与 freshness 的 denominator/current/missing 逐一对上。

---

## 五、A 轮为什么 base_pass=0、formal=0

先把三组硬数字摆出来【实测】：

1. screen_run_input：L1 **8675** 行 + L2 **84** 行 = **8759** = universe_count，**passed 行 0 条** → base_pass 0、formal 0、l9 0。
2. L1 里 reason_codes 含 metric_lookahead 的 = **7492** 行；metric_json 里 end_date=2026-12-07 的 = **7492** 行（精确吻合）。
3. A 的 input 中 nav_last_date 分布：2026-12-07 **7761** 行、2026-12-04 500、null 376、2026-10-30 60、2026-12-01 9 —— **12-07 净值当天已经到货**。

链条（每步都有实测支撑）：

1. A 用 fund 表口径做覆盖率门禁：universe=**8770**（fund 表活跃 bond）。12-07 覆盖 7763/8770 = **88.52% < 90%**；12-04 覆盖 8259/8770 = 94.17% ≥ 90% → 有效净值日被压回 **2026-12-04**，screen_run.nav_as_of=2026-12-04。
2. 指标侧按最新一期算到 **2026-12-07**：metric.by_end_date=[12-07:7490, 12-04:491]，metric_as_of=2026-12-07 > nav_as_of=2026-12-04 → warnings 出现 **metric_lookahead**。
3. L1 以 metric_lookahead 拒掉 7492 只（样本 fcode 000003：as_of=2026-12-04、nav_last_date=2026-12-07、reason_codes=["metric_lookahead"]、metric_json end_date=2026-12-07）。其余 L1 拒因 no_1y_metrics 1038、estab_date_missing 686、metric_sparse_nav 469、no_nav 376…
4. L1 只过 84 只，L2（buyable_confirmed_no）把 84 只全拒 → passed=0 全局 Zero。
5. 发布侧：guard.precheck 判 **as_of_mismatch**（screen_run nav_as_of=12-04 != 当日 as_of=12-07）→ ok=False，daily run 记 failed/notes=publish_guard_precheck，无 attempt 行。

**结论（数据能证明的部分）**：A 的 0 不是「净值没到」，而是**池定义不同**——同一份 12-07 净值，在 8089 冻结池里覆盖 **92.64%**（过线，有效日=12-07），在 8770 全量活跃池里只有 **88.52%**（不过线，有效日被压回 12-04）；压回之后又和 12-07 的指标错配，L1 用 lookahead 清掉 7492 只。

【推断】A 的 detail_json 只列 as_of_mismatch、没有 empty_boards，是因为**容器版 guard.py 用 `sum(counts.values())==0` 判空榜**，而 A 有 bond_watch 2 只 → 空榜不成立，formal=0 被非正式榜掩盖（这正是工作树里 B2/F-12 要修的点：新版用 `formal_total==0`，A 会同时报 empty_boards）。

---

## 六、新版门禁（工作树 gate.py / guard.py）对 B 轮的逐条判定

### 6.0 前置事实

- 被测代码：`fundana/publish/gate.py`（76386B，2026-12-08 15:23 修改）、`fundana/publish/guard.py`（11791B，2026-12-08 14:48 修改）——**都晚于 Gen94 提交（13:28）**，生产当日用的是镜像内旧版。
- **原样重放会直接崩**【实测条件 + 实测 schema】：gate.py:486-489
  ```python
  run = conn.execute(
      "SELECT run_id, business_date, nav_as_of, metric_as_of, status,"
      " COALESCE(context_id,'') AS context_id FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
  ```
  0045 的 screen_run 没有 context_id 列（实测 pragma：23 列，无 context_id）→ `sqlite3.OperationalError: no such column: context_id`，evaluate() 抛异常，**一条 check 都产不出来**。
- 因此下面的逐条判定是【推断】：假设已应用 0046（表/列存在但无数据）。
- 关键输入事实【实测】：run_context_v2 ✗、validation_batch ✗、universe_scope_v2 ✗、screen_run.context_id ✗、run_context.context_id ✗、nav_cross_check.batch_id ✗、nav_cross_check.date_class ✗、publication.context_id ✗（全库 67 表）。
- runcontext.load_by_run 对 B 会命中**旧表** run_context（WHERE screen_run_id=? OR run_id=? 取到 1 行）→ 返回 dict **无 context_id 键** → gate 里 ctx_id=""、legacy_only=True。
- cross.batch_for_run 首行 `if not _has_table(conn,'validation_batch'): return None` → 恒 None。

### 6.1 逐条 check（37 条 = 生产版 34 条 + 新增/改写的 validation_context、validation_batch、pit_provenance 前置判定口径）

| # | check | severity | 结论 | 依据 |
|---|---|---|---|---|
| 1 | source_incomplete | block | pass | 三个必需源均在 3d 内成功 |
| 2 | risk_unready | block | pass | 365 天指标覆盖 48/48（stable 36+enhanced 12） |
| 3 | no_formal_members | block | pass | 正式入榜 48 只 |
| 4 | formal_count_fold | block | pass | L9 160 / 发布 48 / 折叠 112 = 39+37+36，与 board_trim_json 精确对上 |
| 5 | enhanced_empty | warn | pass | 增强榜 12 只 |
| 6 | **validation_context** | block | **block** | 无 context_id →「该运行没有不可变上下文快照（run_context_v2 缺失），无法证明校验证据属于本轮」legacy_only=True（gate.py:495-500） |
| 7 | **validation_batch** | block | **block** | batch_for_run=None →「本轮校验批次不可用：缺少本轮 daily 校验批次」（gate.py:516-537） |
| 8 | **validation_hard_block** | block | **block** | batch_id=None → summary total 0；require_cross_check 默认 True →「本轮批次 ? 无校验记录（nav_as_of=2026-12-07）」（gate.py:549-569） |
| 9 | validation_tolerance_soft | warn | pass | 12-07 那 24 行 soft=0 |
| 10 | validation_date_alignment | block | pass | nav_rows=0 走 else 分支，占比 0.00% |
| 11 | **validation_cross_source** | block | **warn** | cross_sample 批次取不到 → comparable 0；require_cross_source 默认 False → 降 warn（gate.py:555-562） |
| 12 | artifact_mismatch | block | pass | 门禁时 manifest 248 条与产物一致（最终 files 252、磁盘 253） |
| 13 | revision_unvalidated | block | pass | manifest 结构合法（schema_version/publication_id/run_id/files，无越界路径） |
| 14 | source_disabled | block | pass | 必需源均已注册 |
| 15 | research_degraded | warn | pass | diagnostics/enhanced_near_miss.csv 在 manifest 中 |
| 16 | forward_not_ready | warn | warn | forward_observation 150352 行全 not_ready、matured=0 |
| 17 | valuation_unavailable | warn | warn | fundgz 固定下线（写死 warn） |
| 18 | stale_publication | block | pass | gate.py:736-810 走 run_context 分支：nav_eff 12-07==screen_run.nav_as_of；metric 12-07 不早于 nav；cov 92.64≥90 → 无 short；pools_json 缺 → conflicts=[] |
| 19 | pit_provenance | block | pass | pit.resolve(12-07, contract 11.6)：snapshot 无 12-07 行 → daily 分支 24348 行/8116 只，lookahead_rows=0（gate.py:855-867） |
| 20 | data_staleness | warn | pass | 持仓 2026Q3 / 费率 2026-11-11 / 规模 2026-11-03 / profile 2026-12-08 |
| 21 | benchmark_index | warn | pass | CBC_CFZS_00 最新 2026-12-07（age 0） |
| 22 | provenance_integrity | block | pass | 12 张源事实表 missing_total 0 |
| 23 | comparability_freshness | block | pass | 旗标 2026-12-07 / contract 一致 / 8116 行 / 正式榜命中不可比 0 |
| 24 | index_repair_pending | info | not_applicable | 本期只做债券型 |
| 25 | batch_not_frozen | block | pass | 阈值 daily-2026-12-07-v11 冻结 42 条 |
| 26 | board_drift | warn | pass | 6.2% |
| 27 | family_duplicate | block | pass | 正式榜无多份额重复 |
| 28 | company_cap | block | pass | max 2 / 上限 2 |
| 29 | board_ratio | block | pass | 25.0% ≥ 25% |
| 30 | rank_score_order | block | pass | Spearman(rank,score)=-1.0 |
| 31 | dynamic_boundary | warn | pass | 2.1% ≤ 10% |
| 32 | board_turnover | warn | pass | 15.4% ≤ 25% |
| 33 | cross_board_family | info | pass | 31 个家族跨榜重复（info） |
| 34 | long_board_5y | block | pass | n=20，5 年覆盖≥60% |
| 35 | lifecycle_coverage | warn | pass | 生命周期样本 1819 只（清盘 1819、合并 0、458 只有历史净值） |
| 36 | dsr_skill | warn | warn | 未登记 DSR |
| 37 | report_consistency | block | pass | L9 160 / 发布 48 / cohort 17 / 成熟 0 |

（第 1-5、9-10、12-37 条的判定依据直接复用了生产版 gen94 publication_gate 的实测结论 + 对应输入数据；第 6-8、11、18、19 条按工作树代码重新判定。）

### 6.2 三类归因

**(a) 新机制缺历史证据 —— 4 条（全部与 0046 未上线有关）**
- validation_context【block】：run_context_v2 表不存在、screen_run.context_id 列不存在、旧 run_context 行无 context_id → ctx_id 空。
- validation_batch【block】：validation_batch 表不存在 → batch_for_run 恒 None。
- validation_hard_block【block】：batch_id=None → 分母 0；旧版之所以 pass，只是因为它按 nav_as_of 去 summarize，恰好看到 12-07 的 24 行 cross_source 抽样（不是本轮校验）。
- validation_cross_source【warn】：cross_sample 批次同样取不到 → 降级。

**(b) 历史数据质量问题 —— 2 条，均不 block**
- nav_cross_check 旧口径：同一轮 daily 校验 17062 行被写在 business_date=2026-12-08（任务日，pair_kind=same_source），而标的净值日 2026-12-07 只有 24 行 cross_source 抽样 → 任何按 nav_as_of 找证据的门禁都只能看到 24 行（gate.py:482-483 的 F-01 注释就是这条教训）。
- date_class 缺失（列在 0046 才加）→ 新门禁的 by_date_class/legacy_rows 统计为空；fund_metric 无 2026-12-07 的 PIT 快照（snapshot 最新 2026-09-30，contract 11.5）→ pit 只能落 daily 分支（B 恰好 pass）；forward_not_ready 因 matured=0 恒 warn。

**(c) 真实筛选异常 —— 0 条**。所有筛选侧 check 全 pass，且数字自洽：formal 48、board_ratio 25.0%、rank_score_order -1.0、company_cap 2、long_board_5y 20、report_consistency 一致、17062 行校验里同日可比不一致仅 2 行。

【推断】即便 validation_batch 存在并正确指向 12-08 那批 17062 行，validation_hard_block 的分母是同日可比（pass 13356 + soft 3136 + mismatch 2 = 16494），不一致 2/16494 = **0.0121% < 1%** → 该条仍为 pass。这轮不存在因筛选/行情而生的阻断。

---

## 七、nav_cross_check 旧口径统计

business_date 分布（前 10）【实测】：

| business_date | 行数 |
|---|---|
| 2026-12-08 | **17062** |
| 2026-12-07 | **24** |
| 2026-12-04 | 16294 |
| 2026-12-03 | 16294 |
| 2026-12-02 | 16286 |
| 2026-12-01 | 16224 |
| 2026-11-30 | 24 |
| 2026-11-27 | 16214 |
| 2026-11-26 | 16211 |
| 2026-11-25 | 16213 |

business_date=2026-12-08（17062 行）：pass 13356、soft 3136、missing 343、soft_lag 84、date_shift 80、undetermined 58、mismatch **2**、missing_a 2、stale 1。
pair_kind/basis：same_source/same_day 16494、same_source/value_only 345、same_source/no_nav 114、same_source/same_day_label_conflict 54、same_source/shifted 52、same_source/stale 2、same_source/no_snapshot_date 1。

business_date=2026-12-07：**仅 24 行，全部 pass**，pair_kind=cross_source、basis=same_day、distinct date_a=1。

【实测】fund_nav_daily 最大 nav_date=2026-12-07；该日 fund_nav_daily 共 7763 行（7763 只，unit_nav 非空 7763），其中活跃 bond 7763 只。即：**12-07 的 24 行是跨供应商抽样，12-08 的 17062 行才是本轮 daily 同源校验**，旧口径按任务日归档。

---

## 八、结论

1. **Gen 94 是真实成功的发布**【实测】：publication generation=94 status=committed（13:28:09）、attempt 6 committed、.publication_current 指向 48069f…、publication_state.json generation 94、validated.json gate=warning（blocks=[]）、正式榜 48 只（stable 36 + enhanced 12）、L9 160。
2. **A 轮从未发布**【实测】：daily-ab8b5c failed（notes=publish_guard_precheck），failed 原因是 guard.precheck 的 as_of_mismatch（nav 12-04 vs as_of 12-07），且 publication_attempt 无该 run 任何行。
3. **A 的 base_pass=0 是池口径问题**【实测】：8770 全量池把 12-07 覆盖率压到 88.52% → 有效日回到 12-04 → 与 12-07 指标错配 → L1 用 metric_lookahead 清掉 7492 只；而同一份数据在 8089 冻结池里是 92.64%，直接过线（B 轮）。
4. **新版门禁若重放 B 轮**：先在 0045 库上因 `no such column: context_id` 直接崩（无任何 check）；假设 0046 就位，则 blocks = **validation_context / validation_batch / validation_hard_block**（strict → blocked），warnings 另加 validation_cross_source / forward_not_ready / valuation_unavailable / dsr_skill。
5. **阻断性质**：3 条 block **全部是「新机制缺历史证据」**（run_context_v2、validation_batch、context_id/batch_id 当时不存在），另有 1 条 warn 同类；属「历史数据质量」的只有 forward_not_ready（warn）与 date_class 缺失、旧口径批次落错业务日；**真实筛选异常 0 条**。
6. **归因纠正要点**：不要把这轮说成「数据坏了/筛选没选出东西」。B 轮的数据侧证据是干净的（48 只正式、折叠 112 条可逐笔对上、不一致率 0.0121%）；被拦下的原因是新门禁要一份当时系统还没开始生产的证据。

---

## 附：查询命令（可直接复现）

```bash
cd C:/Users/nick/Documents/fund
docker exec -i fundana-api python - < audit/2026-12-api-audit/stage51/gen94_probe_core.py      > /tmp/core.txt
docker exec -i fundana-api python - < audit/2026-12-api-audit/stage51/gen94_probe_freshness.py > /tmp/fresh.txt
docker exec -i fundana-api python - < audit/2026-12-api-audit/stage51/gen94_probe_gate.py      > /tmp/gate.txt
```

核心 SQL（脚本内同样）：

```sql
-- A/B 全列
SELECT * FROM screen_run WHERE run_id IN ('20261208T073224-screen-75f289','20261208T132728-screen-4553f3');
-- 发布链
SELECT * FROM publication WHERE generation=94;
SELECT * FROM publication_attempt WHERE run_id='20261208T132458-daily-d710f9';
-- 上下文与池
SELECT * FROM run_context;
SELECT reason, COUNT(*) n FROM universe_scope WHERE business_date='2026-12-07' GROUP BY 1 ORDER BY n DESC;
-- 旧口径校验分布
SELECT status, COUNT(*) n FROM nav_cross_check WHERE business_date='2026-12-08' GROUP BY 1 ORDER BY n DESC;
SELECT COUNT(*) FROM nav_cross_check WHERE business_date='2026-12-07';
-- A 的 lookahead 归因
SELECT layer_reached, passed, COUNT(*) FROM screen_run_input WHERE run_id='20261208T073224-screen-75f289' GROUP BY 1,2;
SELECT COUNT(*) FROM screen_run_input WHERE run_id='20261208T073224-screen-75f289'
  AND reason_codes_json LIKE '%metric_lookahead%';
-- 指标覆盖池
SELECT COUNT(*) FROM fund_metric_daily WHERE as_of='2026-12-07' AND formula_contract='fundana-risk-2026.11.6';
```
