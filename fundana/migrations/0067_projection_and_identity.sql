-- 0067: F-99 覆盖证据投影 provenance / F-101 恢复点身份别名 / F-83 成立日核验
--
-- 三件事各自独立，但都要求"可追溯、不覆盖历史"：
--   screen_run_coverage_projection  记录 screen_run 的 coverage_* 五个字段是谁写的、
--                                    依据哪份冻结证据。commit() 写投影时同事务落一行；
--                                    历史发布（gen101）按 D-106 做受控派生补齐时标
--                                    source='derived_backfill'，绝不冒充当时写下的值。
--   recovery_point_alias            恢复点身份以"包内容"为准（manifest 快照指纹），
--                                    同一路径重新登记、或同一包被挂到新路径时只追加
--                                    别名映射，不删除、不改写历史 point_id。
--   fund.estab_verified_at/source   F-83/F-103：未来成立日期只有在核验过官方证据后
--                                    才能把基金移出义务分母；未核验的（含 2027-01-01
--                                    这类占位值）按 unknown_lifecycle 保守计入。
CREATE TABLE IF NOT EXISTS screen_run_coverage_projection (
  run_id               TEXT PRIMARY KEY,
  context_id           TEXT,
  coverage_as_of       TEXT,
  coverage_evidence_id TEXT,
  coverage_pct         REAL,
  coverage_qualified   INTEGER,
  coverage_basis       TEXT,
  source               TEXT NOT NULL,   -- commit / derived_backfill
  provenance_json      TEXT,
  written_at           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_srcp_evidence
  ON screen_run_coverage_projection(coverage_evidence_id);

CREATE TABLE IF NOT EXISTS recovery_point_alias (
  alias_id   TEXT PRIMARY KEY,
  point_id   TEXT NOT NULL,
  path       TEXT,
  reason     TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rpa_point ON recovery_point_alias(point_id);

ALTER TABLE fund ADD COLUMN estab_verified_at TEXT;
ALTER TABLE fund ADD COLUMN estab_source TEXT;
