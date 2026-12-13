-- 0068: F-110 持仓披露口径台账（complete / top5_partial / suspect_sum）
--
-- 背景：季报只披露前五名债券投资明细，半年报/年报披露全部债券明细。旧链路把
-- "披露集合"当完整组合用：某类别没出现就算 0。2026Q3 的跨期污染清理（F-72）把
-- 016662 的转债行删掉后，硬门直接从 block 变 pass —— 缺失被当成 0 造成的假通过。
--
-- 本表只记录「某一期披露覆盖到什么程度」以及「该期在 src 侧的可追溯证据」，
-- 不改写 fund_holding_bond 的行；风险门读取本表判断下界/未知/完整。
-- 版本表 append-only：同一期行数/合计发生变化时（重灌、修复、供应商修订）
-- 追加一行 revision，不删除历史，便于对账"报告期同一、版本不同"的情况。
CREATE TABLE IF NOT EXISTS fund_holding_disclosure (
  fcode           TEXT NOT NULL,
  report_period   TEXT NOT NULL,
  scope           TEXT NOT NULL,      -- complete / top5_partial / suspect_sum / unknown_scope
  n_holdings      INTEGER,
  sum_pct         REAL,
  bond_alloc_pct  REAL,
  observed_at     TEXT,               -- src 侧该期最近写入时间（采集时点，不是报告期）
  first_seen_at   TEXT,               -- 本地首次得到该期数据的时点
  raw_sha256      TEXT,
  basis           TEXT,               -- 判定依据（ratio/rows/sum 的说明）
  determined_at   TEXT NOT NULL,
  PRIMARY KEY(fcode, report_period)
);

CREATE TABLE IF NOT EXISTS fund_holding_disclosure_version (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  fcode           TEXT NOT NULL,
  report_period   TEXT NOT NULL,
  scope           TEXT NOT NULL,
  n_holdings      INTEGER,
  sum_pct         REAL,
  bond_alloc_pct  REAL,
  observed_at     TEXT,
  raw_sha256      TEXT,
  revision_reason TEXT,               -- first_record / same_period_rewrite / depth_change / repair
  prev_json       TEXT,               -- 上一版本 {scope,n_holdings,sum_pct,observed_at}
  recorded_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_hh_disclosure_period
  ON fund_holding_disclosure(report_period, scope);
CREATE INDEX IF NOT EXISTS ix_hh_version_key
  ON fund_holding_disclosure_version(fcode, report_period, id);
