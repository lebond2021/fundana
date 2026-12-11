-- 0065 · Stage 6.14 §8：前瞻观察 append-only 修订留痕（F-86）
--
-- 现状（2026-12-11 生产，已核实）：forward_observation 201,192 行 / 2,875 只；
-- 30d matured 22,903、not_ready 27,395；90/180/365d 各 50,298。这些行一直是原地
-- 覆写：一条 matured 究竟什么时候算出来、基于哪一版输入、有没有被重算过，
-- 事后全都答不上来（computed_at 每轮被覆盖）。
--
-- 本迁移只加留痕，**不改任何判定口径**：horizon 30/90/180/365 与
-- matured / not_ready / unverifiable 的定义一行不动。
--
-- 幂等性说明：迁移由 schema_migration 版本表驱动（db.migrate 只应用未登记的版本），
-- 重复执行 migrate 不会重跑 ALTER。SQLite 没有 ADD COLUMN IF NOT EXISTS，
-- 因此"列已存在则跳过"落在代码侧：forward.record_revision 用 PRAGMA table_info
-- 判断 forward_observation 是否已有 revision_no / last_computed_at，
-- 缺列时只写能写的列，不抛异常（旧库、旧行照样能读能算）。

-- 修订台账：只追加，永不回写、永不删除。
-- 一条 observation 的 revision_no 与这里该 observation 的行数严格相等（首写 = 1）。
CREATE TABLE IF NOT EXISTS forward_observation_revision(
  revision_id          TEXT PRIMARY KEY,
  observation_id       TEXT NOT NULL,       -- cohort_id|fcode|horizon_days（forward.observation_id）
  cohort_id            TEXT,
  fcode                TEXT,
  horizon_days         INTEGER,
  revision_no          INTEGER NOT NULL DEFAULT 0,
  is_initial           INTEGER NOT NULL DEFAULT 0,  -- 1 = 该 observation 的首次落库（无前值）
  prev_status          TEXT,                -- 首写为 NULL（不存在前状态）
  new_status           TEXT NOT NULL,
  prev_value           TEXT,                -- 观察载荷 JSON（状态 + 结果数值 + 依据字段）
  new_value            TEXT,
  prev_return_pct      REAL,                -- total_return_pct 单列出来，便于直接查数值变化
  new_return_pct       REAL,
  inputs_version       TEXT,                -- 这次计算用的是哪一版输入（publication_id / run_id）
  computed_at          TEXT NOT NULL,       -- 这次计算发生的时刻（本地日期用于 same_day_revision_of）
  reason               TEXT,                -- 触发原因：cohort_freeze / due_only_refresh / nav_backfill / status_flip
  publication_id       TEXT,
  same_day_revision_of TEXT                 -- 同一 observation 当天上一条 revision_id
);
CREATE INDEX IF NOT EXISTS idx_fwd_rev_obs ON forward_observation_revision(observation_id, revision_no);
CREATE INDEX IF NOT EXISTS idx_fwd_rev_cohort ON forward_observation_revision(cohort_id, computed_at DESC);
CREATE INDEX IF NOT EXISTS idx_fwd_rev_inputs ON forward_observation_revision(inputs_version);
CREATE INDEX IF NOT EXISTS idx_fwd_rev_same_day ON forward_observation_revision(observation_id, computed_at);

-- 观察行上的两个留痕指针：
--   revision_no     = 该行当前值对应的修订号（0 = 迁移前的历史行，从未留痕）
--   last_computed_at = 最近一次**求值**时刻（无论值有没有变）
-- computed_at 语义随之收紧为"当前值产生的时刻"，只在值真的变化时更新。
ALTER TABLE forward_observation ADD COLUMN revision_no INTEGER NOT NULL DEFAULT 0;
ALTER TABLE forward_observation ADD COLUMN last_computed_at TEXT;
