# 回归测试报告（第三阶段）

生成时间：2026-12-08（Asia/Shanghai）
环境：Windows 11 / Python 3.12.10（`fund/.venv`）/ 单元测试 `unittest`；隔离回放用 Docker 镜像 `fundana:replay`（按本阶段工作树构建）
生产库 `/app/var/db/fundana.db`（schema 0043）**只读访问**，全部写入发生在回放卷 `fundana-replay-var`。

---

## 1. 测试基线（改动前）

```
cd fund && .venv/Scripts/python.exe -m unittest discover -s tests -t .
Ran 840 tests in 105.899s
OK (skipped=11)
```

skipped 的 11 项均为需要外部 zstd 命令行/特定环境的用例，与本次改动无关。

## 2. 全量回归（改动后）

```
cd fund && .venv/Scripts/python.exe -m unittest discover -s tests -t .
Ran 900 tests in 134.931s
OK (skipped=11)
```

840 → 900，新增 60 项，全部通过，无失败、无 error。

> 日志里形如 `FAIL 第一次 daily exit=2`、`FAIL heartbeat 不存在`、`FAIL next_run 缺失` 的行是**被测代码自己打印的断言文案**（故障注入用例在验证错误分支），不是测试失败；最终判定只看 `Ran/OK`。

## 3. 分模块结果（本轮新增与受影响）

| 模块 | 项数 | 结果 | 说明 |
| --- | --- | --- | --- |
| `tests/test_runcontext.py` | 14 | OK | **新增**：`classify` 七种 reason、scope 落库、扩容回归、池内分母、run_context 冻结、screen 关联 |
| `tests/test_freshness_consistency.py` | 5 | OK | **新增**：metric_coverage 的 as_of 上界、lookahead_rows、12-08 事故复现、冻结后一致性 |
| `tests/test_emptycheck.py` | 12 | OK | **新增**：空榜 8 类分类 + 7,492 条 lookahead 现场复现 |
| `tests/test_tolerance_tiers.py` | 19 | OK | **新增**：三档容差判定、子集性质网格证明、配置开关、soft 预算 |
| `tests/test_validate.py` | 8 | OK | **改写**：`test_upstream_date_lag_is_not_mismatch` 按新语义断言 `date_shift`/`same_day_label_conflict` |
| `tests/test_screen.py` | 73 | OK | +3：毒化批次不复用、空母体不固化、正常母体仍固化 |
| `tests/test_fetch_cache.py` | 5 | OK | +2：缓存对象缺失回落网络 |
| `tests/test_lifecycle_csrc.py` | 10 | OK | +1：PDF 缓存对象缺失重新下载 |
| `tests/test_batch_a.py` | 26 | OK | +2：门禁按 run_context 判定 |
| `tests/test_daily.py` | 3 | OK | 既有跳过/失败分支 |
| `tests/test_gate_checks.py` | 11 | OK | 门禁三段（hard/date/cross） |
| `tests/test_gate_boundary.py` | 4 | OK | 边界阈值 |
| `tests/test_publish_guard.py` | 19 | OK | 发布守卫（含空榜分类接线） |

## 4. 任务书十项验收逐条对照

| # | 验收项 | 用例 | 结果 |
| --- | --- | --- | --- |
| 1 | 现有全部回归测试 | 全量 900 项 | OK |
| 2 | 新增基金导致 universe 扩容的回归 | `test_runcontext.ScopeTest`：day1 9 只老基金 + NEW1（first_seen=当天）→ universe=9、`discovered_today=1`、nav_as_of 仍 12-07；day2 NEW1 有净值 → universe=10、`included=10`、nav_as_of=12-08 | OK |
| 3 | 同轮 freshness 一致性 | `test_freshness_consistency` ③：20 只池内基金都有 12-07 净值 → ctx.nav_as_of=12-07；再插 514 只 first_seen=12-08、只有 12-04 净值的基金 → 不带池重算退到 12-04，`assess(universe=pool, freeze_as_of=...)` 仍 12-07 且 `as_of_frozen=True`、无 drift | OK |
| 4 | 指标日期与筛选日期一致性 | 同上 ①④：`metric_as_of` 只取 ≤as_of；冻结后 `metric_as_of==nav_as_of`、`lookahead_rows=0`、`base_gate` 不再出 `metric_lookahead` | OK |
| 5 | 历史日期筛选及 lookahead 防护 | 同上 ②：只有 12-07 指标时 `current_pct=0`、`metric_as_of=None`、`lookahead_rows=20`；`test_emptycheck` 用 7,492 条 metric_lookahead 复现 → `context_inconsistent` | OK |
| 6 | 异常空榜与合法空榜区分 | `test_emptycheck` 12 项（ok / compute_failed / universe_collapsed / stale_as_of / data_insufficient / context_inconsistent / criteria_empty / board_anomaly） | OK |
| 7 | 跨源日期错位 | `test_validate`（同日标签冲突→`date_shift`、值匹配邻日不改日期、不判 pass）+ `test_tolerance_tiers.SoftRowTest` | OK |
| 8 | 同源与跨源统计隔离 | `test_tolerance_tiers` 的 `by_status/comparable/mismatch_ratio` 断言 + 回放库 `status_by_basis` 分列（cross_source/same_day 720 行全 pass；same_source/same_day 8,219 行 5,081 pass + 3,136 soft + 2 mismatch） | OK |
| 9 | 新旧容差统计可复现 | `audit/2026-12-api-audit/tolerance_shadow.py`（pre）与 `tolerance_shadow_post.py`（post）两段只读脚本 + `make_tolerance_validation.py` → `tolerance_validation.json`（2 个 measurement，含 SQL 与样本定义） | OK |
| 10 | 失败 daily 的隔离回放及完整发布链路 | 见 §5，replay6/7/8/9 四次完整成功 | OK |

## 5. 隔离回放记录

回放库 = 生产库 12-08 12:2x 的副本（7.39 GB 主库 + 83.7 MB WAL），reports 卷 = 生产 reports 副本，raw 目录 = 生产 raw 副本。**所有回放均为 `--force`，与生产调度无关。**

| # | 条件 | 结果 | 暴露的问题 |
| --- | --- | --- | --- |
| replay1 | 旧镜像 `fundana:1.0.0`（无本阶段代码） | exit=1 | `generation_mismatch: state=1 db=93`、`publication_run_mismatch` → 回放必须用当前工作树重建镜像，且 reports 卷必须与库同源 |
| replay2 | 新镜像，阈值修复前 | exit=1，`formal=17` | 12-08 那轮把全 NULL 阈值固化进 `screen_threshold`（批次 `daily-2026-12-07-v11`），同日重跑读回全 NULL → 全部 `threshold_unavailable` |
| replay3 | +`usable_thresholds` | exit=1，`formal=160` | 门禁重算 freshness 与 screen 冻结值不一致 → `stale_publication` |
| replay4 | +gate 读 `run_context` | exit=1 | gate 手里的 `run_id` 是 screen 的，`run_context` 存的是 daily 的 → 查不到 |
| replay5 | +迁移 0045 + `link_screen_run` | **exit=0** | 首次完整发布成功 |
| replay6 | 重建镜像 + 重置两个卷 | **exit=0**，`generation=94`、`publication_id=735e3aff…`、`publish_verify problems=[]`、pointer symlink、186.9 s | `lifecycle` 阶段失败：raw 对象不存在 |
| replay7 | 补拷 `/app/var/raw`（308 gz / 64 MB） | **exit=0**，`publication_id=1f68026a…`、190.3 s | lifecycle 仍失败 → 不是复制缺失，是 raw 对象真的被清理了 |
| replay8 | +`fetch/http._cached_body` | **exit=0** | lifecycle 仍失败 → 定位到 `lifecycle_csrc` 直接读 `db.get_raw` |
| replay9 | +`lifecycle_csrc` 守卫（最终） | **exit=0**，`publication_id=baa3f719…`、193.7 s、**21/21 阶段 ok** | 无 |

### replay9 明细（最终回放）

```
status ok   run 20261208T124607-screen-c7b757   generation 94
publication_id baa3f7198bbf427094b380900c8e511e   elapsed 193.7s
stages: directory/status/index/snapshot/nav_backfill/nav_gap_queue/run_context/
        cross_check/cross_sample/metrics/comparability/factors/mrar/fuse/screen/
        publish_precheck/publish/publish_verify/maintenance/lifecycle/forward/
        shadow_rank/shadow_forward/db_optimize  → 全部 True
```

回放库断言：

| 项 | 值 |
| --- | --- |
| `schema_migration` 最大版本 | `0045_run_context_screen_link.sql` |
| `run_context` | business_date 2026-12-07 / run_id `20261208T124338-daily-6ebc96` / nav_as_of 2026-12-07 / metric_as_of 2026-12-07 / universe_size 8089 / covered 7494 / coverage_pct 92.64 / hash `30dc82c46792815900adb72839d2641c0bf4ffa5` / screen_run_id 已挂 |
| `screen_run` | `20261208T124607-screen-c7b757`：nav_as_of = metric_as_of = 2026-12-07、universe 8078、base_pass 3075、formal 160、locked 12、published 48、status done |
| `freshness_json` | status ok、`universe_source=run_context`、`frozen_as_of=2026-12-07`、`as_of_frozen=true`、`metric.lookahead_rows=0`、`metric.current_pct=96.53` |
| `publication` | generation 94 committed、nav_as_of 2026-12-07、metric_as_of 2026-12-07（上一代 93：12-04） |
| `publication_attempt` | `20261208T124338-daily-6ebc96` committed（12:46:22→12:46:51） |
| 榜单 | 稳健 36 / 增强 12 / 核心 46 / 核心10 10 / 长期 20 / 观察 107 / 锁定 12 / 新锐 30（tracker formal 48、held 45、returned 3、exited 3） |
| `nav_cross_check` 新语义 | pass/same_day 14,772、soft/same_day 3,136、date_shift 80（54 same_day_label_conflict + 26 shifted）、stale 1、undetermined 57、missing/value_only 343、mismatch/same_day 2 |

**对照失败轮（生产，未修改）**：`20261208T073224-screen-75f289` nav_as_of 2026-12-04、metric_as_of 2026-12-07、universe 8759、base_pass 0、formal 0、`metric_lookahead` 7,492 条。

## 6. 隔离回放成功 ≠ 生产运行成功（必须分开记录）

- 回放读的是 12-08 12:2x 的库快照，12-07 净值已经齐了；生产首轮面对的是「12-08 当日净值 + 12-08 新入库 514 只基金」的现场状态，池规模、覆盖率、榜单都会与回放不同。
- 回放用 `--force` 绕过了 `controlled_skip`；生产两轮（07:30 / 21:30）走正常判定，是否发布由当轮覆盖率与指标覆盖决定。
- 回放写的是 `fundana-replay-var` / `fundana-replay-reports`；回放**当时**生产库与生产 reports 零写入（生产 `schema_migration` 仍是 0043、`publication` 仍是 generation 93）。
  部署后的真机运行见 §8——那一次才是生产写入，两者不能混记。

## 7. 失败项与已知限制

- 本轮无失败用例。
- 11 项 skip 与基线一致（zstd 命令行等外部依赖），未新增 skip。
- 生产库未执行 0044/0045，因此 `run_context`/`universe_scope`/`nav_cross_check` 新列在生产尚不存在——这是**部署时才发生**的变更，见 `production_readiness.md`。

---

## 8. 上线后的追加测试与生产首轮（2026-12-08 13:33，真机运行）

**追加测试**（" + "对应 " + B + "fundana/ops_health.py" + B + " 改取 " + B + "run_context" + B + "，见 " + B + "core_repair_report.md" + B + " §12.1 T20）：

```bash
cd fund && .venv/Scripts/python.exe -m unittest tests.test_ops_health
# Ran 33 tests in 0.090s / OK        （原 31 项 + NavBlockSourceTest 2 项）
```

**全量回归（最终）**：

```bash
cd fund && .venv/Scripts/python.exe -m unittest discover -s tests -t .
# Ran 902 tests in 134.379s / OK (skipped=11)   ← T20 之后

# 再跑（T21 调度器移交修复之后）
Ran 907 tests in 137.985s / OK (skipped=11)
```

| 轮次 | 数量 | 结果 | 时点 |
| --- | --- | --- | --- |
| 基线（改动前） | 840 | OK（skipped=11） | 12-08 上午 |
| 修复后 | 900 | OK（skipped=11） | 12-08 12:4x |
| 上线后追加 T20 | **902** | OK（skipped=11） | 12-08 13:33 |
| 上线后追加 T21（调度器移交） | **907** | OK（skipped=11） | 12-08 13:47 |

**生产首轮（真机，不是回放）**：`docker run ... python -m fundana daily --types bond --force --quiet`

| 项 | 值 |
| --- | --- |
| 退出码 / 状态 | `RC=0` / `status=ok` |
| 阶段 | **24/24 全 ok**（含 `run_context`、`publish_verify`、`lifecycle`） |
| 耗时 | 191.3 s |
| 有效净值日 | `nav_as_of = metric_as_of = 2026-12-07`，池 8,089、覆盖 92.64%、`universe_hash=30dc82c46792` |
| 指标前视 | `lookahead_rows = 0`（12-08 07:30 那轮是 7,492） |
| 筛选 | universe 8,078、`base_pass 3,075`、`formal 160`、`locked 12` |
| 发布 | `generation 94`、`publication_id=48069f312c1548bea388553e2815cfc2`、`publish_verify problems=[]`、pointer `runs/20261208T132728-screen-4553f3/revisions/48069f31…` |
| 榜单 | 稳健 36 / 增强 12 / 核心 46 / 核心10 10 / 长期 20 / 观察 107 / 锁定 12 / 新锐 30 |
| tracker | `prev=63ca7dd6…`，held 45 / returned 3 / exited 3 |
| 前端 | `/api/v1/rankings` 200（返回正式榜单）、`/api/v1/meta/labels` 200、`/api/v1/locked` 200、首页 200 |
| 健康页 | `/api/v1/health/daily` 整体 `ok`：run ok、nav ok（12-07、池口径 8,089、92.64%）、publish ok、scheduler ok、gap ok |

**周末缺口口径（用户确认项 5）**：2026-12-05（周六）、12-06（周日）不是交易日，没有净值是**正常**的，不计入 `nav_gap_queue`（只排「应收未收」），报告里也不当缺口统计。12-04→12-07 的日期跳跃是周末，不是停更。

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


