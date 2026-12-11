-- 0061: P0-2 最小公司行为事件模型（分红/拆分/折算），只存真实供应商证据。
-- 来源优先复用已抓取的 pingzhongdata（Data_netWorthTrend 每点带 unitMoney 文本），
-- 不新增大规模免费 API 调查。事件未经独立公告核验时 verification_status 只能是
-- VENDOR_DECLARED / VENDOR_CONSISTENT / CONFLICT，不得冒充 VERIFIED。
CREATE TABLE IF NOT EXISTS fund_corporate_action (
  event_id TEXT PRIMARY KEY,
  fcode TEXT NOT NULL,
  event_type TEXT NOT NULL,            -- dividend / split / convert
  ex_date TEXT NOT NULL,               -- 除息日/拆分日（业务日）
  announced_at TEXT,                   -- 公告日（供应商未给则 NULL）
  cash_per_unit REAL,                  -- 每份现金分红（元，按 unit_basis 口径）
  split_factor REAL,                   -- 拆分/折算因子（1 份 → factor 份）
  unit_basis TEXT NOT NULL DEFAULT 'pre_split',  -- pre_split / post_split
  source TEXT NOT NULL,
  raw_sha256 TEXT,
  observed_at TEXT NOT NULL,
  available_at TEXT,                   -- 该证据最早可获得日（业务日）
  verification_status TEXT NOT NULL DEFAULT 'VENDOR_DECLARED',
  revision INTEGER NOT NULL DEFAULT 1,
  supersedes_event_id TEXT,
  note TEXT,
  UNIQUE(fcode, event_type, ex_date, source)
);

CREATE INDEX IF NOT EXISTS idx_ca_fcode_date ON fund_corporate_action(fcode, ex_date);
CREATE INDEX IF NOT EXISTS idx_ca_status ON fund_corporate_action(verification_status);

-- 事件采集覆盖状态：区分「确认无事件 / 数据源不覆盖 / 抓取失败 / 未查询」。
CREATE TABLE IF NOT EXISTS fund_corporate_action_state (
  fcode TEXT PRIMARY KEY,
  checked_at TEXT NOT NULL,
  status TEXT NOT NULL,                -- no_event / events_found / not_covered / failed / not_checked
  n_events INTEGER NOT NULL DEFAULT 0,
  nav_points INTEGER,
  detail TEXT
);
