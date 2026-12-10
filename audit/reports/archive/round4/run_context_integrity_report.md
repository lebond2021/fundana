# run_context 与 universe_scope 快照完整性报告

- 结论先行：**当前设计不满足「同一业务日运行快照不可变」。**
- 取证方式：`fund/audit/2026-12-api-audit/stage4/immutability_probe.py` 在 `fundana:1.0.1` 临时库上跑 8 个场景，输出 `immutability_probe.out`；另对生产库只读复核（run_context 仅 1 行、universe_scope 仅 1 个 business_date）。
- 生产未受影响的部分：目前每个业务日只成功跑过一轮，所以「现存那一行」恰好就是发布轮；一旦同日多轮（晚间 + 次日补跑、人工 --force、并发），历史即被覆盖。

## 1. 设计与代码路径

| 对象 | 主键 | 写入方式 | 代码位置 |
|---|---|---|---|
| `run_context` | `business_date` | `INSERT OR REPLACE INTO run_context(business_date, run_id, nav_as_of, metric_as_of, universe_size, covered_on_as_of, coverage_pct, universe_hash, type_codes, source, created_at)` —— **列表里没有 screen_run_id** | `fund/fundana/runcontext.py:180-217 build()` |
| `universe_scope` | `(business_date, fcode)` | 先 `DELETE FROM universe_scope WHERE business_date=?`，再整批重写（含被排除的基金） | `runcontext.py:120-152 build_scope()` |
| 发布关联 | — | `UPDATE run_context SET screen_run_id=? WHERE business_date=?` | `runcontext.py:242-250 link_screen_run()` |
| 指标日期 | — | `UPDATE run_context SET metric_as_of=? WHERE business_date=?` | `runcontext.py:281-287 record_metric_as_of()` |
| 读取 | — | `latest()` = `ORDER BY business_date DESC LIMIT 1`；`load_by_run(run_id)` 也是按 business_date 反查 | `runcontext.py` 读取段 |

关键后果：`INSERT OR REPLACE` 的列清单里没有 `screen_run_id`，所以**任何一次新的 build() 都会把已关联的 screen_run_id 置回 NULL**。

## 2. 八场景实测（隔离库）

| 场景 | 操作 | 结果 | 判定 |
|---|---|---|---|
| S1 | 早间轮 A 发布 → 同业务日再建 B 上下文 | 行变 `run_id=daily-B`、`screen_run_id=NULL`；`load_by_run('screen-A')` 与 `load_by_run('daily-A')` 均返回 **None** | **发布轮上下文被抹掉** |
| S2 | 同业务日多次 `--force` | 只剩最后一行；hash 相同但 `created_at` 全被改写 | 不可变失败 |
| S3 | 第一轮成功发布，第二轮因数据问题失败（未 link） | 已发布轮上下文 None；`latest()` 返回**失败轮**（`screen_run_id=NULL`、coverage 100%） | **健康检查会读到失败轮** |
| S4 | 同业务日新增 5 只 `discovered_today` | universe 仍 10，但 scope 行 10→15（被排除基金也整批重写） | 池成员口径漂移 |
| S5 | 历史日 2026-12-04 补跑 | 新增独立行，12-07 行仍在 | 不同业务日不互相覆盖（唯一正确项） |
| S6 | 并发交错：build X → build Y → link X → record Y | 最终行 `run_id=daily-Y` + `screen_run_id=screen-X` **混搭** | **跨轮串味** |
| S7 | 新一轮 build 后进程崩溃 | `latest()` 直接返回该未完成轮；`run_context` **无 status 列**，无法区分进行中/已发布 | 无状态位 |
| S8 | 池内净值全删 | `ctx.nav_as_of=None`、`coverage_pct=None`、`by_date=[]` | 见 §3 |

## 3. 无有效净值日时的回退是否制造假日期

代码：`fund/fundana/daily.py:188` → `as_of = ctx.get("nav_as_of") or nav_date`。

- `run_context` 阶段会记 `ok=False`（`daily.py:189`），但**不阻断**。
- 于是 `as_of` 回退成**任务运行日**，后续 `freshness.metric_coverage`、跳过判定、screen 都用这个假日期。
- 兜底链路：screen 侧 `nav_as_of` 仍会由 `engine.py:2145` 重算，若真无净值则 `screen_run.nav_as_of` 为空 → `guard.py:87-93` 报 `screen_run_without_nav_as_of`；若与 `as_of` 不等 → `as_of_mismatch`；即便侥幸相等，`emptycheck` 还会用 `universe_collapsed`/`stale_as_of`/`criteria_empty` 拦。
- **判定**：回退本身是脏的（把「没有有效日」写成「今天有效」），但**当前不构成误发布**——被 guard + emptycheck 两层挡住。风险在于「某天净值覆盖 0% 但指标仍新鲜」时，跳过判定会拿假日期去比 `prev_effective`，可能把本该 skip 的轮次放行到 screen。**列为 P2，需在 context 迁移时一并修（status 位 + 不回退）**。

## 4. 可追溯性缺口（即使上下文没被覆盖也不够）

发布 revision 目录 `runs/20261208T132728-screen-4553f3/revisions/48069f31…/` 内含：
- `validated.json`：有 `nav_as_of`、有 `universe` **计数**，**无 `universe_hash`、无成员清单、无排除原因**；
- `decisions/*.json`：只覆盖 48 只入榜基金；
- 各榜单 csv。

即：一旦 `run_context`/`universe_scope` 被覆盖，**无法从发布产物重建当轮的基金池成员、排除原因、净值日期与 universe_hash**。这与「已发布版本必须可审计」的要求冲突。

## 5. 最小迁移方案（未实施，待批准）

目标：不改业务语义，只把「业务日一行」改成「运行一行 + 明确当前有效行」。

```sql
-- 0046_run_context_immutable.sql（草案）
CREATE TABLE run_context_v2 (
  context_id      TEXT PRIMARY KEY,          -- 新 uuid，运行级
  run_id          TEXT NOT NULL,
  business_date   TEXT NOT NULL,
  screen_run_id   TEXT,
  nav_as_of       TEXT,
  metric_as_of    TEXT,
  universe_size   INTEGER,
  covered_on_as_of INTEGER,
  coverage_pct    REAL,
  universe_hash   TEXT,
  type_codes      TEXT,
  source          TEXT,
  status          TEXT NOT NULL DEFAULT 'building',  -- building|linked|published|failed|superseded
  superseded_by   TEXT,
  created_at      TEXT NOT NULL,
  published_at    TEXT
);
CREATE UNIQUE INDEX ux_rc_v2_run ON run_context_v2(run_id);
CREATE INDEX ix_rc_v2_bd ON run_context_v2(business_date, status);

CREATE TABLE universe_scope_v2 (
  context_id TEXT NOT NULL,
  fcode      TEXT NOT NULL,
  included   INTEGER NOT NULL,
  reason     TEXT,
  estab_date TEXT,
  first_nav_date TEXT,
  last_nav_date  TEXT,
  nav_on_date    TEXT,
  created_at TEXT,
  PRIMARY KEY (context_id, fcode)
);
```

配套改动（按依赖顺序）：
1. `runcontext.build()` 改为「插入新 context 行（status=building）」，不再 REPLACE；`build_scope()` 按 `context_id` 写入。
2. `link_screen_run()` / `record_metric_as_of()` 改为 `WHERE context_id=?`，并在 link 时置 `status='linked'`。
3. `latest()` 改为「取 `status IN ('linked','published')` 的最新业务日」；新增 `latest_published()` 供健康检查用；`load_by_run()` 改为按 `run_id` 直查（唯一索引保证）。
4. 发布成功时置 `status='published'`，并把上一行置 `superseded_by`。
5. `ops_health`（T20）改读 `latest_published()`；`daily.py:188` 去掉 `or nav_date` 回退，改为「无有效日 → 直接 controlled_skip 并记 reason=no_effective_nav_date」。
6. 回填：把现有 1 行（12-07）搬进 v2 并置 `published`；v1 表保留只读，双写一个发布周期后再删。
7. 验证：把本报告的 S1–S8 场景全部重跑，要求 S1/S2/S3/S6/S7 全部「历史行不变、按 run_id 可查、latest_published 不返回失败轮」。

代价与风险：新增 2 张表 + 5 处读写改造；`universe_scope` 9,215 行/业务日 → 每天新增 9,215 行（年增约 230 万行，可接受）；需要一次迁移与一轮隔离回归（建议 ≥900 项全量）。

## 6. 验收结论（对应第十二节问题 4）

**同一天多次运行会破坏历史运行快照** —— 已由 S1/S2/S3/S4/S6/S7 六个场景实测证实，且生产库当前只剩 1 个业务日 1 行上下文，一旦发生第二轮即不可恢复。修复前不应把「已发布版本可审计」当作已满足。
