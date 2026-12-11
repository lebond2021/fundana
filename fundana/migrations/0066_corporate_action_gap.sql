-- 0066: F-94 公司行为"缺失发现队列"。
-- 目的不是补数据，而是把"净值序列里疑似有分红/拆分、但事件表没有记录"的
-- 基金日变成可跟踪的工作项：每条缺口保留原始信号、单位、来源与可用时刻，
-- 状态机推进（detected → confirmed_event / amount_unknown / conflict /
-- not_event / insufficient_evidence → resolved），并留 append-only 修订。
-- 硬约束：队列里的任何金额都**不得**进入正式收益计算（return_basis 仍走
-- 已登记事件 / 累计净值差 / 日增长 / 价格代理四级）。
CREATE TABLE IF NOT EXISTS corporate_action_gap (
  gap_id TEXT PRIMARY KEY,             -- sha1(fcode|date|signal)[:20]
  fcode TEXT NOT NULL,
  date TEXT NOT NULL,                  -- 观测到的业务日
  prev_date TEXT,                      -- 上一个有净值的业务日
  candidate_ex_date TEXT,              -- 推定除息/拆分日（通常等于 date）
  signal TEXT NOT NULL,                -- acc_divergence / split_jump / unit_only_drop / weekly_gap
  raw_value REAL,                      -- 原始值（不换算）
  raw_unit TEXT,                       -- per_share / per_10_shares / factor / pct
  nav_change REAL,                     -- 当日单位净值变化
  acc_change REAL,                     -- 当日累计净值变化
  implied_amount REAL,                 -- 推导金额（per_share，仅参考）
  amount_unknown INTEGER NOT NULL DEFAULT 1,
  source TEXT NOT NULL,                -- 证据来源（em_pzd / em_b1 / ...）
  raw_sha256 TEXT,
  observed_at TEXT NOT NULL,
  available_at TEXT,
  priority INTEGER NOT NULL DEFAULT 3, -- 1 正式榜/年化翻转/accum_proxy，2 周频，3 其它
  attempts INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'detected',
  event_id TEXT,                       -- 确认后关联 fund_corporate_action.event_id
  note TEXT,
  revision INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(fcode, date, signal)
);

CREATE INDEX IF NOT EXISTS idx_cag_status ON corporate_action_gap(status, priority, date);
CREATE INDEX IF NOT EXISTS idx_cag_fcode ON corporate_action_gap(fcode, date);

-- append-only：状态每变一次写一行，绝不原地覆盖历史判断。
CREATE TABLE IF NOT EXISTS corporate_action_gap_revision (
  gap_id TEXT NOT NULL,
  revision INTEGER NOT NULL,
  status TEXT NOT NULL,
  amount_unknown INTEGER,
  event_id TEXT,
  note TEXT,
  actor TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (gap_id, revision)
);
