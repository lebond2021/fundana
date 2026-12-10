-- 0044: 运行上下文冻结 + 跨源校验语义列
-- 背景（第三阶段）：
--   P0-01 同一次 daily 内 metrics 用 12-07、screen 重算 freshness 得 12-04，根因是 universe
--          在 fuse 阶段扩容后覆盖率跌破阈值，导致同轮 as_of 漂移。
--   P0-02 覆盖率分母取 fund 全表活跃代码，新入库无净值基金直接稀释分母。
--   P0-03 nav_cross_check 只有 status，无法区分"同源内部一致性"与"跨供应商一致性"，
--          也无法区分"日期错位"与"真实数值冲突"。
-- 本迁移只加列/加表，不改任何既有列语义，历史行保持原样（pair_kind/basis 为 NULL）。

-- 每个业务日的基金池口径（可追溯的纳入/排除台账）
CREATE TABLE IF NOT EXISTS universe_scope(
  business_date TEXT NOT NULL,
  fcode         TEXT NOT NULL,
  included      INTEGER NOT NULL,      -- 1 纳入分母 / 0 排除
  reason        TEXT NOT NULL,         -- included | grace_new_fund | liquidated | merged
                                       -- | not_yet_effective | no_nav_never | stale_no_nav
                                       -- | discovered_today | type_excluded
  estab_date    TEXT,
  first_nav_date TEXT,
  last_nav_date  TEXT,
  nav_on_date    INTEGER,              -- 该业务日是否有净值 0/1
  created_at     TEXT NOT NULL,
  PRIMARY KEY(business_date, fcode)
);
CREATE INDEX IF NOT EXISTS idx_universe_scope_inc
  ON universe_scope(business_date, included, reason);

-- 本轮运行上下文（与 run_stage 的 detail_json 互为冗余，便于直接查询）
CREATE TABLE IF NOT EXISTS run_context(
  business_date  TEXT PRIMARY KEY,
  run_id         TEXT NOT NULL,
  nav_as_of      TEXT,
  metric_as_of   TEXT,
  universe_size  INTEGER,
  covered_on_as_of INTEGER,
  coverage_pct   REAL,
  universe_hash  TEXT,
  type_codes     TEXT,
  source         TEXT,                 -- universe_scope_v1
  created_at     TEXT NOT NULL
);

-- 跨源校验语义列
ALTER TABLE nav_cross_check ADD COLUMN pair_kind TEXT;   -- same_vendor | cross_vendor
ALTER TABLE nav_cross_check ADD COLUMN basis TEXT;       -- same_date | date_mismatch | data_lag
                                                         -- | stale_snapshot | undetermined | missing_side
ALTER TABLE nav_cross_check ADD COLUMN date_a TEXT;      -- A 侧自报净值日（ISO）
ALTER TABLE nav_cross_check ADD COLUMN date_b TEXT;      -- B 侧（库内）净值日（ISO）
CREATE INDEX IF NOT EXISTS idx_cross_pair_kind
  ON nav_cross_check(business_date, pair_kind, basis, status);
