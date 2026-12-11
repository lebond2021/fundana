-- 0063：基金生命周期 / 披露义务 / 数据可用性三态（Stage 6.11 §7.2）
--
-- 与既有 fund_lifecycle（Stage 6.10 的清算公告证据表：status/effective_date/raw_json）分开：
-- 那张表记的是"某年某月某份清算报告说了什么"，本表记的是"今天该怎么认定"。
--
-- 三件事不能混：
--   lifecycle_state    NOT_EFFECTIVE / ACTIVE / TERMINATED / UNKNOWN
--   disclosure_state   DUE / NOT_DUE / UNKNOWN
--   availability_state AVAILABLE / NO_VENDOR_NAV_SERIES / SOURCE_FAILURE / NOT_CHECKED / CONFLICT
-- 商业渠道"查不到净值"只说明 availability，不能反推 NOT_DUE，也不能反推已终止。

CREATE TABLE IF NOT EXISTS fund_lifecycle_state (
  fcode              TEXT PRIMARY KEY,
  lifecycle_state    TEXT NOT NULL,
  disclosure_state   TEXT NOT NULL,
  availability_state TEXT NOT NULL,
  estab_date         TEXT,
  first_nav_date     TEXT,
  last_nav_date      TEXT,
  obs_freq_days      INTEGER,
  evidence           TEXT,
  checked_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lifecycle_state ON fund_lifecycle_state(lifecycle_state, disclosure_state);
