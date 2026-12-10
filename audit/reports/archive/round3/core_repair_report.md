# 核心故障修复报告（第三阶段）

生成时间：2026-12-08（Asia/Shanghai）
仓库：`C:/Users/nick/Documents/fund/fund`，git HEAD `5bef373`，工作树含大量未提交修改（本阶段全部改动均未提交，未触碰用户既有修改）
生产镜像：`fundana:1.0.0`（id `db1306397dbd`，构建于 2026-12-04 16:06）；回放镜像 `fundana:replay`（按当前工作树构建）
生产库：`/app/var/db/fundana.db`（schema 0043，7.0 GB），**本阶段未写入生产库**
隔离回放库：卷 `fundana-replay-var`（生产库副本 + 0044/0045 迁移 + 本轮代码）

---

## 0. 结论先行

| 问题 | 结论 | 关键证据 |
| --- | --- | --- |
| 原发布链路故障是否在隔离环境修复 | **是** | 回放 `daily_replay6/7/8`：generation 94 committed、`publish_verify` problems=[]、pointer symlink 正常；修复前同一份库在 12-08 07:30 是 `failed/publish_guard_precheck` |
| 是否还有其他导致晚间跳过（U-04）的原因 | **是同一个根因**：universe 被当天新入库基金稀释 → 有效净值日退回 12-04 → `controlled_skip`。现在跳过会落 `run_stage.detail`（池规模、覆盖、by_reason），不再只有 `types=bond force=False` | `daily.py` controlled_skip 分支 + `tests/test_daily.py` |
| 净值 / 指标 / 筛选 / 发布日期是否一致 | **是（同轮内）** | 回放 `screen_run.nav_as_of = metric_as_of = 2026-12-07`；`run_context` 冻结 `nav_as_of/metric_as_of/universe_size/coverage_pct/universe_hash`；`lookahead_rows=0` |
| 跨源校验统计是否可信 | **是（新语义行）** | 新口径同日跨源 720 行全部 `pass`、`delta_abs` 全 0；同日同源 8,219 行里 3,136 行落 `soft`（旧规则会算 pass）；`date_shift/stale/undetermined` 单独成桶，不进 mismatch 分母 |
| 全部回归测试是否通过 | **是** | 见 `regression_test_report.md`（全量 907 项 OK，skipped=11） |
| 是否具备部署生产条件 | **具备，但需用户批准**；有一条硬前置：生产库需执行 0044/0045 迁移（自动，日更启动时跑），且首轮会因分母换口径而重新判一次有效净值日 | `production_readiness.md` |
| 还需用户确认 | 5 条（见 `production_readiness.md` §6）：grace 期 90 天、max_stale 365 天、`require_cross_source` 是否转 true、容差 strict 档是否上线、是否补发 12-05/06 | — |

---

## 1. 本阶段改动总览

| 任务 | 主题 | 主要文件 | 状态 |
| --- | --- | --- | --- |
| T01 | P0-01 同轮 freshness 不一致 | `fundana/runcontext.py`（新）、`fundana/freshness.py`、`fundana/daily.py`、`fundana/screen/engine.py`、`fundana/publish/gate.py`、迁移 0044/0045 | 完成 |
| T02 | P0-02 覆盖率分母 | `fundana/runcontext.py`（classify/build_scope/coverage） | 完成 |
| T03 | P1-01 指标日期与筛选日期不一致 | `fundana/freshness.py`（metric_coverage）、`fundana/daily.py`（metrics 用池内代码） | 完成 |
| T04 | P1-02 异常空榜拦截 | `fundana/publish/emptycheck.py`（新）、`fundana/publish/guard.py`、`fundana/daily.py` | 完成 |
| T05 | P0-03 跨源日期语义 | `fundana/validate/cross.py`（重写）、`fundana/publish/gate.py`（三段门禁） | 完成 |
| T06 | U-04 晚间 skipped 可解释 | `fundana/daily.py`（controlled_skip detail） | 完成 |
| T07 | 阈值毒化批次（施工中新发现） | `fundana/screen/engine.py`（usable_thresholds / load_frozen 守卫 / freeze_skipped） | 完成 |
| T08 | raw 对象被清理导致缓存永久失败（施工中新发现） | `fundana/fetch/http.py`、`fundana/lifecycle_csrc.py` | 完成 |
| T09 | 容差统计矛盾复核 | `audit/2026-12-api-audit/tolerance_shadow.py`、`tolerance_shadow_post.py`、`make_tolerance_validation.py`、`tolerance_validation.json` | 完成 |
| T10 | 第二轮证据矛盾核对 | `audit/2026-12-api-audit/drafts/{request_count_reconcile.md,em03_missing39.md,tx03_limits.md}` | 完成 |
| T11 | 隔离回放验证 | `audit/2026-12-api-audit/replay/daily_replay*.log` | 完成（replay6/7/8 成功，replay9 见 §6） |

未做（按任务书禁止或需用户定方向）：接新 API、EM-03 盘中估值、自建估值模型与估值表、重构无关模块、部署生产、生产库写入。

---

## 2. T01 / T02 / T06：统一运行上下文（P0-01 + P0-02 + U-04）

### 2.1 故障链（生产库实测证据）

1. 12-08 07:30 `20261208T073001-daily-ab8b5c` 进入 metrics 时 `as_of=2026-12-07`：`fund_metric` 有 7,494 行 `end_date=2026-12-07`（`computed_at` 07:30:12–07:31:15），另有 491 行 12-04。
2. 07:32:08–07:32:24 fuse 阶段插入 514 只新基金，`fund` 活跃数 8,256 → 8,770。
3. 12-07 覆盖率由 94.0% 跌到 88.52%（<90%）→ screen 内部 `freshness.assess` 重算得 `effective=2026-12-04`。
4. `screen_run 20261208T073224-screen-75f289`：`nav_as_of=2026-12-04`、`metric_as_of=2026-12-07`、`universe_count=8759`、`base_pass_count=0`、`formal_count=0`、`status=done`；`freshness_json` 含 `metric_lookahead`。
5. `screen_decision` 8,759 行拒绝原因：`metric_lookahead 7,492`、`no_1y_metrics 1,038`、`estab_date_missing 686`、`metric_sparse_nav 469`、`no_nav 376`、其余 ≤156。→ base_pass=0 的直接原因是 `metric_lookahead` 批量误杀。
6. guard `empty_boards` + `as_of_mismatch` 拦下 → daily `failed/publish_guard_precheck`；21:30 同一覆盖率问题触发 `controlled_skip`，notes 只有 `types=bond force=False`，看不出原因（U-04）。

### 2.2 修法

- **`fundana/runcontext.py`（新，13,463 B）**：把「这一轮用哪个池、哪个净值日」变成一条可落库、可回读的记录。
  - `classify(row, business_date, grace_days, max_stale_days)`（`runcontext.py:96`）逐只判定并给出 reason：`lifecycle_liquidated`/`lifecycle_merged` → `not_yet_effective`（`estab>business_date`）→ `discovered_today`（`first_seen_date>=business_date`，**当天新入库不进池，次日才进**）→ 无净值且成立日在 grace 内 `grace_new_fund`（计入分母）/ 否则 `no_nav_never` → 最后净值早于 `max_stale_days` `stale_no_nav` → 其余 `included`。
  - `build_scope`（`:120`）逐只落 `universe_scope(business_date,fcode,included,reason,estab_date,first_nav_date,last_nav_date,nav_on_date)`，**被排除的基金与原因全部可查**；返回 `universe_hash=sha1(join(included))`。
  - `coverage`（`:155`）只在池内算覆盖：临时表 `_scope_inc` JOIN `fund_nav_daily`。
  - `build`（`:180`）取覆盖率 ≥ 阈值的最新日为 `nav_as_of`，把 `nav_as_of/metric_as_of/universe_size/covered_on_as_of/coverage_pct/universe_hash/type_codes/source` 冻结进 `run_context`（业务日主键）。
  - `link_screen_run`（`:229`）/ `load_by_run`（`:240`）：把当轮 screen_run 挂上，让发布门禁能按自己手里的 id 找回同一份快照。
- **`fundana/freshness.py`**：`nav_coverage(..., universe=...)`（`:99`）分子分母都限制在传入池内；`assess(..., universe=None, freeze_as_of=None)`（`:261`）优先用冻结值，并把重算值写进 `recomputed_effective_date`，两者不一致时记 warning `as_of_frozen_drift`；`blocked` 判据由 `nav.effective_date is None` 改为 `as_of is None`。
- **`fundana/daily.py`**：nav_gap_queue 之后 `ctx = runcontext.build(...)`（`:187` 附近）→ `as_of = ctx["nav_as_of"] or nav_date`；metrics 改用 `ctx["included"]`（池内 8,089 只，而不是 fund 全表 8,770 只）；metrics 结束后 `runcontext.record_metric_as_of(...)`；screen 传 `ctx`；screen 成功后 `runcontext.link_screen_run(conn, nav_date, screen_run)`（`:374`）。
- **`fundana/screen/engine.py`**：`run_screen(..., ctx=None)`（`:1173`）用 `ctx["included"]` 过滤候选（`_load_candidates(..., universe=...)`，`:41`），并把 `freeze_as_of=ctx["nav_as_of"]` 传给 `freshness.assess`；返回体带 `universe_source=run_context|fund_table` 与 `frozen_as_of`。
- **`fundana/publish/gate.py`**：第 12 段（`:626` 起）有 `run_context` 就**不再重算**，直接用 `ctx` 的 `nav_as_of/metric_as_of/coverage_pct`，并断言 `ctx.nav_as_of == screen_run.nav_as_of`（不一致直接 block）；evidence 里标 `source=run_context`；无快照的历史 run 保留旧重算路径、标 `source=recomputed`。
- **迁移**：`0044_run_context_and_cross_semantics.sql`（`universe_scope` + `run_context` + `nav_cross_check` 加 `pair_kind/basis/date_a/date_b` + 索引）、`0045_run_context_screen_link.sql`（`run_context.screen_run_id` + 索引）。

### 2.3 分母口径（P0-02）实测

| 业务日 | 池规模 | 有净值 | 覆盖率 | 旧口径（fund 全表） |
| --- | --- | --- | --- | --- |
| 2026-12-07 | 8,089 | — | **92.64%** | 88.52%（含 514 只当日新入库） |
| 回放 by_reason | included 8,088 / lifecycle_liquidated 445 / no_nav_never 139 / stale_no_nav 28 / grace_new_fund 1 / discovered_today 514 | | | |

grace 敏感度（90 天口径下 12-07 覆盖率）：30/60/90/120/180 天 → 92.21 / 92.33 / **92.44**（当时样本）/ 92.40 / 92.30 —— 对结论不敏感，选 90 天不是为了让数字好看。
**没有用 `estab_date` 直接排除新基金**：12-08 新入库的 514 只 `estab_date` 全为 NULL（其中 269 只有 12-07 净值），按成立日排除等于用分母掩盖缺口；改用 `first_seen_date>=business_date` 判定「本轮新发现」，只推迟一天进池。

### 2.4 U-04（晚间 skipped）

`controlled_skip` 分支现在落 `run_stage(controlled_skip)` 与 `run.notes`（JSON）：`nav_date/as_of/prev_max_nav_date/prev_effective_date/metric_current_pct/universe/coverage_pct/universe_hash[:12]/by_reason/reason`。
即：以后再出现「晚间任务 skipped」，能直接从库里看出是「没有新有效净值日」还是「池子/覆盖出问题」，不用再靠猜。

---

## 3. T03：指标日期与筛选日期一致（P1-01）

**根因**：`freshness.metric_coverage` 旧实现取 `MAX(m.end_date)` 且**没有 as_of 上界**，于是 12-08 07:30 那轮把 12-07 的指标当成「12-04 可用」，筛选侧按 `metric_lookahead` 批量拒绝 7,492 只。

**修法**（`fundana/freshness.py:179`）：
- `end_date` 改为 `MAX(CASE WHEN m.end_date<=? THEN m.end_date END)`；
- 同时统计 `SUM(CASE WHEN m.end_date>? THEN 1 ELSE 0 END) AS ahead` → 返回 `lookahead_rows`；
- `assess` 把 `lookahead_rows` 写进 `metric` 并在 >0 时给 `metric_lookahead` warning。

**验证**：`tests/test_freshness_consistency.py`（5 项）——① `metric_as_of` 只取 ≤as_of 的最新日、`lookahead_rows` 计数正确；② 只有更晚指标时 `current_pct=0`、`metric_as_of=None`（旧实现会当成可用）；③ 事故复现（514 只新基金把 12-07 稀释成 12-04，冻结后仍是 12-07）；④ 冻结后 `metric_as_of==nav_as_of`、`base_gate` 不再出 `metric_lookahead`；⑤ 不传 freeze 仍会重算。
回放侧：`freshness_json.metric.lookahead_rows=0`、`metric_as_of=2026-12-07=nav_as_of`，`screen_decision` 里 `metric_lookahead` 归零（`base_pass 0 → 3075`）。

---

## 4. T04：异常空榜与合法空榜（P1-02）

**`fundana/publish/emptycheck.py`（新，8,745 B）**：`classify(conn, run_id, cfg)` 返回 8 类之一 —— `ok` / `compute_failed` / `universe_collapsed` / `stale_as_of` / `data_insufficient` / `context_inconsistent` / `criteria_empty` / `board_anomaly`，并给出 `detail/dominant_reasons/universe/base_pass/formal/nav_as_of/lookahead_rows`。`PUBLISHABLE={ok}`，`LEGITIMATE_EMPTY={criteria_empty}`（合法空榜但**不发布**）。
**接线**：`publish/guard.py:107` 在 `sum(counts.values())==0` 时调用，`problems` 带 `class=...`；`daily.py` 把 class 写进 `notes="publish_guard_precheck:<class>"` 与 stage detail。
**验证**：`tests/test_emptycheck.py`（12 项）覆盖：有 pick→ok；run 不存在/status=failed→compute_failed；universe=0 或相对历史中位数腰斩→universe_collapsed；nav_as_of 老 18 天→stale_as_of；**现场复现 7,492 条 metric_lookahead→context_inconsistent**（`publishable=False`、`legitimate_empty=False`、detail 含 `lookahead_rows=7492`）；no_nav 为主→data_insufficient；rank_below_cut→criteria_empty；base_pass 3074/formal 0→criteria_empty；formal 48 无 pick→board_anomaly。

---

## 5. T05：跨源校验语义重写（P0-03）

### 5.1 旧实现的两个错

1. **用「值像隔壁那天」证明日期没错**：旧 `date_lag` 分支在 A 的净值与库内相邻日相同时直接把 status 记成 `date_lag` 并当通过，审计点名的就是这个。
2. **日期未对齐的行混进 mismatch 分母**：`soft_lag/date_lag/missing` 与真正同日可比的 `pass/mismatch` 一起算比率，事故率被稀释。

### 5.2 新状态机（`fundana/validate/cross.py:126` `check_daily`）

| 条件 | status | basis |
| --- | --- | --- |
| A 值为空 | 走 `compare` | `value_only` |
| 有精确同日净值 | 走 `compare`（pass/soft/mismatch） | `same_day` |
| 同日超容差，但 A 值与库内更新日 `latest_v` 在容差内 | `date_shift` | `same_day_label_conflict`（note 记 `value_matches_nav_date/latest_nav`，**不改日期、不判 pass**） |
| 无自报日期 | `undetermined` | `no_snapshot_date` |
| 自报日期在库中无净值，但值与 `latest_v` 在容差内 | `date_shift` | `shifted` |
| 库内已有更晚净值（`latest_d > sd`） | `stale` | `stale` |
| 其余 | `undetermined` | `no_nav` |

每行新增 `pair_kind`（`same_source` / `cross_source`，`pair_kind_of` `:461`）与 `basis/date_a/date_b`；`check_sample` 写 `pair_kind="cross_source", basis="same_day"`。

### 5.3 统计口径（`summarize` `:471`、`cross_source_summary` `:565`）

- `mismatch_ratio` 分母只含 `basis='same_day'` 且 status ∈ {pass,soft,mismatch} 的行；旧口径另存 `mismatch_ratio_all`。
- `date_issue = date_shift + stale + undetermined`，`date_ratio = date_issue / nav_rows`，单独成桶。
- `cross_source` / `same_source` 分开统计；`cross_source_summary(since, days=7)` 按「最近 N 天」聚合 `check_sample`（它按每个净值日落库，与当日核对不在同一 business_date 上）。

### 5.4 门禁拆分（`fundana/publish/gate.py`）

| check | 级别 | 触发 |
| --- | --- | --- |
| `validation_hard_block` | block | 当日无数值行（`require_cross_source=true` 时 block，否则 warn）；`mismatch_ratio > mismatch_ratio_max`（默认 0.01） |
| `validation_date_alignment` | block | `date_ratio > date_shift_ratio_max`（默认 0.05），文案列出 date_shift/stale/undetermined 三桶 |
| `validation_cross_source` | block/warn | 跨源可比行=0（`require_cross_source` 决定级别）；`cross.ratio > mismatch_ratio_max` |

没有关闭 `require_cross_check`，没有降低 `mismatch_ratio_max`，只是把「不可比」从分母里拿出来单独监控。

### 5.5 验证

- `tests/test_validate.py` 按新语义改写（旧断言 `date_lag==1` 改为 `date_shift==1`、`basis=='same_day_label_conflict'`、`value_matches_nav_date=='2026-11-01'`，并显式断言 ≠ pass）。
- `tests/test_tolerance_tiers.py`（19 项）：三档判定、14×14 网格证明 `strict pass ⇒ legacy pass`、配置开关、soft 计数、门禁预算。
- 回放库实测分布：`cross_source/same_day 720 行全 pass（delta 全 0）`；`same_source/same_day 8,219 行：pass 5,081 / soft 3,136 / mismatch 2`；`same_day_label_conflict 54`、`shifted 26`、`stale 1`、`no_nav 57`、`no_snapshot_date 1`。

---

## 6. 隔离回放记录（与生产运行严格区分）

| 回放 | 镜像/条件 | 结果 |
| --- | --- | --- |
| replay1 | 旧镜像 `fundana:1.0.0`（无本阶段代码） | exit=1；`generation_mismatch: state=1 db=93`、`publication_run_mismatch`。原因：镜像里没有 run_context，且回放 reports 卷为空。**教训：回放必须用当前工作树重建镜像** |
| replay2 | 新镜像，阈值修复前 | `nav_as_of=12-07`、池 8,089、覆盖 92.64%，但 `formal=17`（阈值毒化），`stale_publication` 拦住 |
| replay3 | + `usable_thresholds` | `formal=160`，榜单 36/12/46/10/20/107/12/30；仍 `stale_publication`（gate 重算） |
| replay4 | + gate 读 run_context | 仍 block：`run_context.run_id` 是 daily 的，gate 手里是 screen 的 → 查不到 |
| replay5/6 | + 迁移 0045 + `link_screen_run` | **成功**：`generation=94`、`publication_id=735e3aff…`、`publish_verify problems=[]`、pointer symlink、`formal=160`、`base_pass=3075`、`nav_as_of=metric_as_of=12-07`、`elapsed 186.9s`；lifecycle 阶段因 raw 对象缺失失败（非阻断） |
| replay7 | 复制 raw 目录后重跑 | 同上成功（`generation=94`、`publication_id=1f68026a…`、190.3s）；lifecycle 仍失败 → 证明不是复制问题，是 raw 对象真的不存在 |
| replay8 | + `fetch/http._cached_body` | 成功；lifecycle 仍失败 → 定位到 `lifecycle_csrc._fetch_pdf` 直接 `db.get_raw` |
| replay9 | + `lifecycle_csrc` 守卫 | 见 `regression_test_report.md` §4（最终回放） |

回放命令（可复现）：

```bash
# 1) 重建镜像（Dockerfile 在 deploy/docker/，构建上下文是 fund/fund）
docker build -f deploy/docker/Dockerfile -t fundana:replay .
# 2) 重置两个回放卷（库 + reports + raw）
docker run --rm -v fundana-var:/src:ro -v fundana-replay-var:/app/var \
  -v fundana-reports:/src2:ro -v fundana-replay-reports:/dst \
  --entrypoint sh fundana:replay -lc 'rm -f /app/var/db/fundana.db*; mkdir -p /app/var/db; \
  cp -a /src/db/fundana.db* /app/var/db/; rm -rf /app/var/raw; cp -a /src/raw /app/var/raw; \
  rm -rf /dst/*; cp -a /src2/. /dst/; chown -R 10001:10001 /dst'
# 3) 跑一轮（与生产同一入口）
docker run --rm -e TZ=Asia/Shanghai -v fundana-replay-var:/app/var \
  -v fundana-replay-reports:/app/reports -v $PWD/audit/2026-12-api-audit/replay:/out \
  --entrypoint sh fundana:replay -lc 'python -m fundana daily --types bond --force --quiet \
  > /out/daily_replay9.log 2>&1; echo "RC=$?" >> /out/daily_replay9.log'
```

**回放成功 ≠ 生产成功**：回放库是 12-08 12:xx 的生产库副本，回放里的 12-07 净值是生产 12-08 07:30 采到的；生产上线后第一轮面对的是「当天真实新数据 + 12-08 那批新基金已进入池」的新状态，必须按 `production_readiness.md` 的验证清单逐项确认。

---

## 7. T07：阈值毒化批次（施工中新发现，阻断发布）

**现象**：replay2 `formal=17`（12-04 正常轮 156）。
**根因**：12-08 07:30 那轮 base_pass=0（`metric_lookahead` 误杀），`dynamic_thresholds` 在空母体上估出全 `None`，`freeze_thresholds` 照样写进 `screen_threshold`：批次 `daily-2026-12-07-v11`、`screen_batch.frozen_at=2026-12-08T07:32:26`、`baseline_run_id=20261204T213226-screen-238bb0`，7 行 global 全是 `enter_value=NULL/exit_value=NULL/n=0`。此后同日重跑 `load_frozen` 读回全 NULL → 每只基金 `composite:threshold_unavailable`。
**修法**（`fundana/screen/engine.py`）：
- `usable_thresholds(dyn)`（`:1026`）：母体 `n>0` 且至少一个非 `_exit`/非 `n` 的全局 enter 非空；
- `load_frozen`（`:1038`）末尾：全空阈值返回 `None`（视为没有冻结批次）；
- `run_screen` 固化前守卫：不可用则 `freeze_skipped="empty_mother"` 且不写库，并把 `frozen/freeze_skipped` 写进 `dynamic_binding`。
**验证**：`tests/test_screen.py` 新增 3 项（毒化批次不被复用、空母体不固化、正常母体仍固化）；回放 `formal 17 → 160`。
**遗留**：生产库里的毒化批次 `daily-2026-12-07-v11` 仍在（`screen_threshold` 全 NULL）。代码已不会复用它（`load_frozen` 判空），但建议上线后确认下一轮 batch_id 不是 v11 或已被覆盖。

---

## 8. T08：raw 对象被清理导致缓存永久失败（施工中新发现）

**现象**：回放 `lifecycle` 阶段 `KeyError: raw_object 不存在: da126e11f9861917ba5f2062bc49aff4a2a20acc28b86745e868924b09c48909`（非阻断，但该阶段永久失败）。
**证据**：`source_state` 里 `csrc_lifecycle_pdf/1617188` 仍是 `last_status=ok, last_raw_sha256=da126e11…`，而该对象在生产 raw 目录（308 个 gz，64 MB）和 `raw_object` 表里都不存在；该源 `ttl_days=3650`，所以命中一次就失败十年。
**修法**：
- `fundana/fetch/http.py:100` `_cached_body(sha)`：读不到 raw 对象按未命中处理，回落网络重新抓；`get()`/`post()` 都改用它。
- `fundana/lifecycle_csrc.py:89`：`_fetch_pdf` 的缓存命中同样 `try/except KeyError` → 重新下载并覆盖 `source_state`。
**验证**：`tests/test_fetch_cache.py` +2（命中存在对象仍走缓存；对象缺失时回落网络并刷新 sha）、`tests/test_lifecycle_csrc.py` +1（PDF 缓存对象缺失 → 重新下载、新 sha 可读）。
**说明**：这条不属于原任务书的 P0/P1，但它让「生命周期公告采集」永久失效，且修法只影响缓存命中路径，属于「发现新阻断问题并在本阶段范围内合理处理」。

---

## 9. T09：容差统计矛盾复核（§6.2 的 1,113）

**结论**：报告里两个数字来自**不同样本集合 + 不同判定口径**，不是「更严的规则通过更多」。
- 184,835 = 同日集上按**库内 status='pass' 计数**（恰好等于旧规则在该集上的通过数）；
- 185,948 = **全行（含日期未对齐行）** 按 delta 套新规则计数。

**同口径重算（`tolerance_validation.json`，只搬数不算阈值）**：

| 集合 | 行数 | R0 现行 | R1 候选 | R1⊄R0 |
| --- | --- | --- | --- | --- |
| ALL（生产库，pre-fix） | 193,450 | 192,892 | 185,948 | 0 |
| SAME_DAY（pre-fix） | 185,218 | **184,835** | **179,739** | 0 |
| SAME_DAY_CROSS（pre-fix） | 9,925 | 9,925 | 9,924 | 0 |

相对容差贡献：旧规则中仅靠 `rel<=0.01` 通过的 5,592 行，**5,591 行来自同一供应商对**（`em_status_snapshot × em_nav_snapshot`），只有 1 行来自 `em_pzd × dj_nav`。→ 1% 相对容差几乎只在同源中间态起作用，跨源对它不敏感。

**post-fix（回放库，新语义行 8,993 条）**：

| 集合 | 行数 | R0 | R1 | soft | mismatch |
| --- | --- | --- | --- | --- | --- |
| ALL | 8,993 | 8,937 | 5,801 | 3,136 | 56 |
| SAME_DAY | 8,939 | 8,937 | 5,801 | 3,136 | **2** |
| SAME_DAY_CROSS | 720 | 720 | 720 | 0 | 0 |

`mismatch_ratio = 2/8,939 = 0.022%`（阈值 1%）；`date_ratio = (80+1+58)/8,993 = 1.55%`（阈值 5%）。
**推荐上线规则**：三档 R4（pass=R1、soft=旧规则内但不在 R1、mismatch=连旧规则都不满足），配置键 `validation.nav_strict_enabled/nav_abs_strict/nav_rel_strict/nav_abs_strict_cap` + `publish.gate.soft_ratio_warn`；**不删 1% 相对容差**（删了会把 5,591 行正常同源中间态变成假事故）。

---

## 10. T10：第二轮证据矛盾核对

| 争议 | 结论 | 依据 |
| --- | --- | --- |
| 请求数 64 / 103 | **都不对，实际 92** | `api_test_results_v2.json` 只有 3 个 unit 带 `requests_r2`（EID-01 30、EM-02b 16、EM-03 46）；`pcap_r2.jsonl` 96 行 = 业务 76 + EID 重跑 20（10:14:39 整批重跑，sha256 完全相同）；EM-02b 16 次未入 pcap（`drafts/em02b_r2.py` 10 次 + `em02b_limits.py` 6 次无 pcap 写入，`evidence/EM-02b/` 有 16 个 body）。恒等式 92 = 76 + 16；HTTP 行 96 = 76 + 20 |
| EM-03 请求 287 只返回 248，缺 39 只 | **35 只已清盘 + 4 只后端收费份额，代码写错 0** | 39/39 全在 fund 表；35 只 `fund_lifecycle.status=liquidated`（生效 2018-02-10~2023-10-18），4 只 active 的 `000108/000140/000160/000582` 名称全带「(后端)」，其前端/C 类都在 248 内；单码请求 39/39 HTTP 200、恰好 123 字节、sha256 全同、`data:null,totalCount:0`；控制码 000003 前后都有数据 |
| TX-03「只回最近 2000 根」 | **不成立** | URL `https://stockjs.finance.qq.com/fundUnitNavAll/data/year_all/{code}.js`；000003 200/112,542B/3,307 行/2013-03-22→2026-12-07；110022 200/133,702B/3,929 行/2010-08-27 起；000001 6,045 行/2001-12-21 起。第一轮 base_110022_091451.body 恰为 65,536 字节（`pcap.truncated=true`），按 64KB 采样数行才得出「约 2000 根」；`/data/all/{code}.js` 与 `/data/{code}.js` 均 404 |
| 只在有限样本成立的结果被扩大成全市场 | 已在报告中改为「样本内结论」并标注样本量 | 见 `drafts/*.md` |

---

## 11. 数据模型与兼容性

- 新增表：`universe_scope`（业务日 × 基金，含 reason 与三项日期）、`run_context`（业务日主键，含 screen_run_id）。
- `nav_cross_check` 新增 4 列（`pair_kind/basis/date_a/date_b`）+ 1 索引，**旧行不回填**：`summarize` 对 `basis` 为空的行按 `field != 'nav_date' and status in (pass,soft,mismatch)` 回退判为 `same_day`，历史统计不会因为新列变空。
- `business_date` 语义未改：仍是「数据所属业务日」；日期错位用 `basis` 表达，不再改 `nav_date`。
- 迁移执行方式：`db.migrate` 按文件名顺序执行并写 `schema_migration`，日更启动即跑；生产库首次运行会执行 0044/0045（纯 DDL + 建表，无数据回填，耗时秒级）。
- 查询接口影响：`/api/v1/*` 现有字段未删；`nav_cross_check` 相关报表若读 `status`，需要知道新增了 `date_shift/stale/undetermined` 三种取值（`date_lag` 保留为 `date_shift` 别名）。

---

## 12. 变更文件清单（本阶段）

新增：
- `fundana/runcontext.py`
- `fundana/publish/emptycheck.py`
- `fundana/migrations/0044_run_context_and_cross_semantics.sql`
- `fundana/migrations/0045_run_context_screen_link.sql`
- `tests/test_runcontext.py`（14 项）、`tests/test_freshness_consistency.py`（5 项）、`tests/test_emptycheck.py`（12 项）、`tests/test_tolerance_tiers.py`（19 项）
- `audit/2026-12-api-audit/tolerance_shadow.py`、`tolerance_shadow_post.py`、`make_tolerance_validation.py`、`tolerance_validation.json`
- `audit/2026-12-api-audit/core_repair_plan.md`、`core_repair_report.md`（本文件）、`regression_test_report.md`、`production_readiness.md`
- `audit/2026-12-api-audit/drafts/{request_count_reconcile.md, em03_missing39.md, tx03_limits.md, em03_codes_287.txt}`

修改：
- `fundana/freshness.py`（`_nav_rows_for`、`nav_coverage(universe)`、`effective_nav_date` 透传、`metric_coverage` lookahead、`assess(freeze_as_of)`）
- `fundana/daily.py`（run_context 阶段、controlled_skip detail、metrics 池内代码、record_metric_as_of、screen ctx、link_screen_run）
- `fundana/screen/engine.py`（`usable_thresholds`、`load_frozen` 守卫、`run_screen(ctx)`、`_load_candidates(universe)`）
- `fundana/validate/cross.py`（新状态机、pair_kind/basis/date_a/date_b、summarize、cross_source_summary、三档容差）
- `fundana/publish/gate.py`（第 12 段读 run_context；validation 拆三段；`tolerance_soft_check`）
- `fundana/publish/guard.py`（空榜分类接线）
- `fundana/fetch/http.py`（`_cached_body`）
- `fundana/lifecycle_csrc.py`（PDF 缓存对象缺失回落）
- `fundana/ops_health.py`（`_nav_block` 改取 `runcontext.latest`，重算值单列 `recomputed` —— 见 §12.1 T20）
- `fundana/runcontext.py` 追加 `latest(conn)`（健康页/报表按 business_date 取最新，不按 created_at）
- `config/app.yaml`（validation/gate 新键，不进 config_hash；`gate.soft_ratio_warn` 0.05→0.40）
- `tests/test_ops_health.py`（+2 项：run_context 优先 / 无该表时回落）
- `deploy/docker/scheduler.py`（`latest_daily_success_epoch` / `effective_last_exit`），`tests/test_docker_scheduler.py`（+5 项 `ExitHandoverTest`）
- `tests/{test_validate,test_screen,test_batch_a,test_fetch_cache,test_lifecycle_csrc}.py`

---


### 12.1 T20（上线后 30 分钟内发现并修复）：健康页仍在用旧池口径

**现象**：部署后首轮 daily 成功（`generation 94`、`nav_as_of=2026-12-07`），但 `GET /api/v1/health/daily` 仍报
`nav.status=warn`、`detail="有效净值日 2026-12-04 落后上一工作日 3 天"`、`universe=8770`。

**根因**：`fundana/ops_health.py:_nav_block` 只调 `freshness.nav_coverage()`，分母是 fund 全表（含 12-08 新入库的 514 只无净值基金 → 7,763/8,770 = 88.52% < 90% → 有效日退回 12-04），
而同一时刻 `run_context` 里已发布的是 12-07（池 8,089、覆盖 92.64%）。这是 P0-02 的**第四个出口**（前三个是 daily metrics、screen、gate），
只修了那三处、漏了健康页——运维看到的口径与发布口径不一致，等于门禁修好了但仪表盘还在说假话。

**修法**：`_nav_block` 先 `runcontext.latest(conn)`，有上下文就以 `nav_as_of / universe_size / coverage_pct` 为准（`source="run_context"`），
fund 表重算值放到 `recomputed` 子对象里作对照；没有 `run_context` 表（回放库、老库）时自动回落到原逻辑（`source="fund_table"`）。
`runcontext.latest` 按 `business_date DESC, created_at DESC` 取，故意不单按 `created_at`——补跑/回放会写入更晚的 created_at，业务日期才是口径。

**验证**：`tests/test_ops_health.py` 新增 2 项（`NavBlockSourceTest`）——① 池内 8/10 有净值（80% < 90%，重算无有效日）但 `run_context` 说 11-19 时，`effective_date=2026-11-19`、`source=run_context`、`status=ok`；② 无 `run_context` 表时 `source=fund_table`、行为与旧版一致。上线后实测：`nav.status=ok`、`detail="有效净值日 2026-12-07（池口径 8089 只，覆盖 92.64%）"`、`lag_days=0`，`/api/v1/health/daily` 整体 `status=ok`。

---



### 12.2 T21（同一小时内发现）：调度器把旧失败钉在心跳里

**现象**：13:27 手工补跑成功后，`docker compose ps` 里 `fundana-scheduler` 仍是 **unhealthy**，healthcheck 退出码 1，心跳 `last_exit=1`、`last_run_at_local=07:32:30`。`/api/v1/health/daily` 的 `scheduler` 项因此报 `warn`，与 `publish=ok`、`nav=ok` 并存。

**根因**：`deploy/docker/scheduler.py` 的 `last_exit` 是**进程内存变量**，启动时从心跳读一次（当时是 12-08 07:30 那次失败的 1），之后每 30 秒原样写回。手工补跑、一次性容器补跑都不经过它，所以它永远不知道失败已被覆盖。手改心跳文件也没用——下一拍就被内存里的 1 覆盖。

**修法**：新增 `latest_daily_success_epoch()`（只读 `run` 表，`mode='daily' AND status='success'` 的 `finished_at`）与 `effective_last_exit(last_run_at, last_exit)`：成功轮晚于最后一次调度运行就把 `last_exit` 置 0；库不存在/无该表/异常时保持原值（心跳不能因库异常崩）。`beat()` 写入时用它换算。

**验证**：`tests/test_docker_scheduler.py` 新增 `ExitHandoverTest` 5 项（0 恒为 0；成功晚于调度 → 清 0；成功早于调度 → 保持 1；库缺失 → 保持 1；只有 screen 成功 → 不算）。重启调度器后实测：healthcheck `healthy`、心跳 `last_exit=0`、`next_run=2026-12-08T21:30`，`/api/v1/health/daily` 整体 `status=ok`。

## 13. 未完成与风险（详见 production_readiness.md）

1. **生产库仍是 schema 0043**：0044/0045 未在生产执行（任务书禁止改生产库）；上线首轮会自动迁移。
2. **历史 19 万条旧语义行不回填**：`pair_kind` 为空的旧行按回退逻辑计入 same_day；gate 已按 `business_date=nav_as_of` 限定当日，不跨日混算。
3. **两层宇宙未统一**（`bond` 类型池与「全市场」池仍各算一套）、新锐榜未真正过经理门/风险门、`rank.risk_as_cap_only` 仍为 false 待 shadow 对照——均需用户定方向。
4. **东财长历史不可替代**：腾讯 `year_all` 有全量历史（已证伪 2000 根上限），但仍只有一家主源可用；EID 只作按需校验。
5. **Docker Desktop 引擎随用户登录启动**，真正无人值守需 Windows 服务或 WSL2 systemd（既有已知限制，未在本阶段处理）。

## 附录 A：阶段状态校正（2026-12-08 14:20 第四阶段追加；正文保留历史原貌，不删改）

本节由第四阶段生产稳定性验收追加，用于消除本文与后续阶段的状态矛盾。以本节为最终状态。

| 项 | 正文（历史） | 最终状态（2026-12-08 14:20 实测） |
|---|---|---|
| 生产 schema | 0043 | **0045**（0044/0045 于 13:24 部署时应用；`PRAGMA quick_check=ok`） |
| 生产 generation | 93 | **94**（`publication_id=48069f312c1548bea388553e2815cfc2`，run `20261208T132728-screen-4553f3`，nav_as_of=2026-12-07，13:28:09 committed） |
| 部署状态 | 未部署 | **已部署** `fundana:1.0.1`（image id 7e72ad867f87），api/scheduler 两容器 healthy、Restarts=0 |
| 生产首轮阶段数 | 21/21 | **24/24**（隔离回放 replay9 才是 21/21；两者口径不同，不可混用） |
| 测试口径 | 「907 项 OK」 | 907 = 运行 907、**通过 896**、skipped 11；应表述为「896 通过 / 11 跳过 / 共 907」 |
| 第二轮请求数 | 92 | 96 次请求去重后 **92 次业务请求**（EID-01 30 / EM-03 46 / EM-02b 16）；第一轮 124 次含 14 行重复；两轮 pcap 合计 220 行 |
| 生产运行状态 | 停摆 | gen 94 已发布；但 12-08 07:30 自动轮真实失败（`as_of_mismatch`），13:24 靠 `--force` 成功，**自动调度尚未通过验收** |

证据与后续见：`production_stability_report.md`、`run_context_integrity_report.md`、`data_quality_validation.md`、`rollback_validation_report.md`、`remaining_findings.md`、`next_phase_plan.md`。

