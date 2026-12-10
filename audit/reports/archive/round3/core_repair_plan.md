# 核心故障修复计划（第三阶段）

- 生成时间：2026-12-08（Asia/Shanghai）
- 依据：m03253 第三阶段任务书、第二轮审计（api_test_report_v2.md / integration_audit_v2.md / audit_findings.md / implementation_plan.md）
- 代码基线：git HEAD `5bef373` + 工作区未提交修改（**全部保留**，本阶段只在其上追加）
- 测试基线：840 项 OK（skipped=11），`.venv` Python 3.12.10
- 生产库基线：`/app/var/db/fundana.db`，schema_max=**0043**，7.39 GB
- 生产版本：fundana:1.0.0（镜像 db1306397dbd），容器 fundana-api / fundana-scheduler 均 healthy
- 范围红线（任务书 §一）：不接新外部 API、不接 EM-03 盘中估值、不做自建估值、不建估值表/容器、不重构无关模块、**不部署生产**

---

## 一、故障清单与修复目标

| 编号 | 故障（证据） | 修复目标（可验收） |
| --- | --- | --- |
| P0-01 | 同一次 daily 内 freshness 不一致：20261208T073224 轮 metrics 用 as_of=2026-12-07，screen 内重算得 2026-12-04 | 一次 run 内 universe / nav_as_of / metric_as_of / screen / publication 共用同一份冻结快照 |
| P0-02 | 覆盖率分母取 `fund` 全表：07:32 fuse 插入 514 只无净值新基金，12-07 覆盖率 94.0%→88.52%，effective 退到 12-04 | 分母改为「有效基金池」，逐只落库可追溯；新发现基金不当日进池，成立未满开放期但有净值的计入 |
| P1-01 | 指标日期与筛选日期错位：`metric_coverage` 只取 `MAX(end_date)`，12-07 指标被当成 12-04 可用 → screen_decision 里 metric_lookahead 7,492 行，base_pass=0 | 指标 as_of 上界受 nav_as_of 约束，超界行计 `lookahead_rows`；筛选只用 `end_date <= as_of` 的指标 |
| P1-02 | 异常空榜与合法空榜不分：guard 只有一句 `empty_boards` | 空榜分五类（compute_failed / universe_collapsed / stale_as_of / context_inconsistent / data_insufficient / criteria_empty / board_anomaly），归因写 notes 与 stage |
| P0-03 | 跨源校验日期错位：值像隔壁那天就判 `date_lag` 并踢出分母 | 日期维度独立：date_shift / stale / undetermined 单列，不进 mismatch 分子；mismatch 分母只含同日同字段真比过的行；同源与跨源分开统计 |
| U-04 | 晚间任务 skipped 原因不可见（notes 只有 `types=bond force=False`） | skip 时写 controlled_skip stage + notes JSON（nav_date / as_of / prev_effective / coverage / by_reason / universe_hash） |
| T-01 | 第二轮 §6.2 容差统计自相矛盾（新规则更严却多通过 1,113 行） | 同口径重算，给出子集证明；推荐规则与实测规则逐字一致 |

---

## 二、任务分解与依赖

依赖关系（`→` 表示必须先完成）：

```
A 证据批（只读，不改业务代码）
  T01 容差统计复核 ─┐
  T02 基金池口径取证 ─┤
  T03 证据矛盾核对（EM-03 39 只 / 请求数 / TX-03 上限）─┘
        │
        ▼
B 发布链路批（P0-01 / P0-02 / P1-01 / P1-02 / U-04）
  T04 迁移 0044（universe_scope / run_context / nav_cross_check 新列）
        → T05 runcontext.py（classify + build_scope + coverage + build + record_metric_as_of）
        → T06 freshness.py（池内覆盖率 / lookahead / freeze_as_of）
        → T07 daily.py 接线（run_context stage、included 池、controlled_skip 证据、record_metric_as_of）
        → T08 screen/engine.py（ctx 冻结 + 池内候选）
        → T09 emptycheck.py + guard/daily 归因接线
C 跨源批（P0-03 / T-01）
  T10 validate/cross.py 语义重写（date_shift / stale / undetermined / basis / pair_kind）
        → T11 gate.py 三块拆分（hard_block / date_alignment / cross_source + soft 预算）
        → T12 容差三档（compare strict / summarize soft / _tol_label）
D 验收批
  T13 新增 5 个测试模块 + 改写旧语义测试
        → T14 全量回归
        → T15 失败 daily 隔离回放（副本库 + 0044 + 新代码）
        → T16 容差影子测试 post-fix 复测
        → T17 五份交付文档 + 上线/回滚方案
```

---

## 三、任务明细

| ID | 任务 | 依赖 | 主要文件 | 状态 | 验收口径 |
| --- | --- | --- | --- | --- | --- |
| T01 | 容差影子测试：同口径重算 R0/R1/R2/R3 + 推荐三档 R4 | — | `audit/2026-12-api-audit/tolerance_shadow.py`、`tolerance_validation.json` | 完成（pre-fix 已测，post-fix 待回放后复测） | `R1_pass_not_R0 == 0`；184,835 vs 185,948 的差额可解释到样本集合 |
| T02 | 基金池口径取证：90 天开放期 + estab 为空但有净值计入 | — | `drafts/`（只读 SQL 记录） | 完成 | 12-07 覆盖率 92.44%（旧口径 88.52%）；grace 30/60/90/120/180 敏感度 92.21–92.44% |
| T03 | 证据矛盾核对 | — | `drafts/em03_missing39.md`、`drafts/tx03_limits.md`、`drafts/request_count_reconcile.md` | 完成 | 39 只逐一归因（35 清盘 / 4 后端收费份额）；请求数正确值 92；「TX-03 只回 2000 根」被证伪 |
| T04 | 迁移 0044 | T01–T03 | `fundana/migrations/0044_run_context_and_cross_semantics.sql` | 完成 | 新库 `db.migrate` 通过；三张表/九个新列存在 |
| T05 | runcontext.py | T04 | `fundana/runcontext.py` | 完成 | classify 七种 reason；build 冻结 run_context；coverage 只在池内统计 |
| T06 | freshness.py 改造 | T05 | `fundana/freshness.py` | 完成 | `nav_coverage(universe=…)` 分子分母同池；`metric_coverage` 受 as_of 上界约束并返回 `lookahead_rows`；`assess(freeze_as_of=…)` 冻结且漂移告警 |
| T07 | daily.py 接线 | T05–T06 | `fundana/daily.py` | 完成 | run_context stage 落库；metrics 只跑池内；controlled_skip 写证据；screen 传 ctx |
| T08 | screen/engine.py 冻结 | T07 | `fundana/screen/engine.py` | 完成 | `run_screen(..., ctx=…)` 用冻结 as_of，候选限定池内 |
| T09 | 空榜分类 | T07 | `fundana/publish/emptycheck.py`、`publish/guard.py`、`daily.py` | 完成 | 七类判定；guard 返回 `empty`；daily notes 写成 `publish_guard_precheck:<class>` |
| T10 | cross.py 语义重写 | T04 | `fundana/validate/cross.py` | 完成 | 同日超容差但值等于别日 → `date_shift`（不改日期、不判 pass）；同源/跨源 `pair_kind`；`basis` 落库 |
| T11 | gate 拆分 + soft 预算 | T10 | `fundana/publish/gate.py` | 完成 | 三条 check：`validation_hard_block` / `validation_date_alignment` / `validation_cross_source` + `validation_tolerance_soft`（warn，不 block） |
| T12 | 容差三档实现 | T10 | `fundana/validate/cross.py` | 完成 | `compare(strict=…)` 返回 pass/soft/mismatch；`summarize` 增加 soft 且排除 nav_date 行；每行 `tolerance` 写明生效规则 |
| T13 | 测试新增/改写 | T05–T12 | `tests/test_runcontext.py`、`test_freshness_consistency.py`、`test_emptycheck.py`、`test_tolerance_tiers.py`、`test_validate.py` | 完成 | 新增 51 项；旧 `test_upstream_date_lag_is_not_mismatch` 按新语义改写 |
| T14 | 全量回归 | T13 | `tests/` | 完成 | 891 项 OK（skipped=11） |
| T15 | 隔离回放 | T14 | `audit/2026-12-api-audit/replay/` | 进行中 | 副本库 + 0044 + 新代码跑 daily，发布链路走通；与生产库、生产容器完全隔离 |
| T16 | 容差 post-fix 复测 | T15 | `tolerance_validation.json`（`measurements[].tag=post_fix`） | 待 T15 | 回放库上重跑影子脚本，三档在「已修日期语义」的数据上重新计数 |
| T17 | 交付文档 | T15–T16 | 五份 md/json + 两份补全 | 进行中 | 任务书 §七 全部文件存在且数字可复现 |

---

## 四、执行纪律（对照任务书 §五，逐条落点）

1. **先记录基线**：git HEAD 5bef373、未提交修改清单、840 项测试基线、生产库 schema 0043、镜像 db1306397dbd —— 已写入本文件头部与 `regression_test_report.md`。
2. **保留未提交修改**：本阶段只做加法与定点替换，未 `git checkout`/`git stash`/`git reset` 任何文件；`git status` 里原有修改项一个未少。
3. **隔离验证**：所有回放跑在 `fundana-replay-var` / `fundana-replay-reports` 两个新建卷上，生产卷 `fundana-var` 只读挂载（`:ro`）用于复制。
4. **小步修改**：T04→T12 每步单独 `compileall` + 相关测试子集，最后才跑全量。
5. **复用现有架构**：run_context 复用 `run_stage` 表的 `detail_json` 通道；universe 复用 `fund` + `fund_lifecycle` + `fund_nav_daily` 现有列，未新增基金主数据表。
6. **不关闸**：`require_cross_check` 未动；`mismatch_ratio_max` 未动；空榜仍然 block，只是加了归因。
7. **不用估值**：全程未读 EM-03/GSZ 字段，未写任何估值表。
8. **不宣称**：隔离回放成功与生产运行成功在 `regression_test_report.md` 分两栏记录，且只写「已回放成功」不写「已连续 N 日稳定」。
9. **不部署**：本阶段止于 `production_readiness.md`，生产容器未重建、生产库未迁移。
10. **新阻断**：回放中若发现新阻断，记在 `core_repair_report.md` 的「新增发现」小节，不顺手扩大改造。

---

## 五、回滚点

| 回滚点 | 触发条件 | 动作 |
| --- | --- | --- |
| R1 代码回滚 | 回放失败且定位在本阶段改动 | `git diff` 反向应用本阶段涉及文件（清单见 `core_repair_report.md` 附录），保留用户原有未提交修改 |
| R2 迁移回滚 | 0044 在生产迁移失败 | 0044 只做 `CREATE TABLE IF NOT EXISTS` + `ADD COLUMN`（SQLite 不支持 DROP COLUMN 前的旧版本需重建表），回滚方式为「不迁移」而非「删表」：新代码在缺列时降级为旧语义（`basis` 为空的回退分支已实现） |
| R3 发布回滚 | 新版本发布后榜单异常 | `python -m fundana publish --allow-older --run-id <上一轮 run>`，指针指回旧 revision |
| R4 调度回滚 | 新调度行为异常 | 容器回退到镜像 db1306397dbd（当前生产镜像），数据库不需要回退（0044 为增量） |

---

## 六、时间线（实际执行顺序）

1. 基线记录 + 三个只读取证子代理（T01–T03）
2. 迁移 0044 + runcontext.py（T04–T05）
3. freshness.py 改造 + daily/engine 接线（T06–T08）
4. emptycheck + guard 归因（T09）
5. cross.py 重写 + gate 拆分（T10–T11）
6. 容差三档（T12）
7. 测试新增与改写 → 全量回归（T13–T14）
8. 隔离回放 + post-fix 复测（T15–T16）
9. 交付文档（T17）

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

