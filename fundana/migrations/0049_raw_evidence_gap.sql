-- F-10：raw 原始证据缺失登记。
--
-- 生产回放里出现过 fetch_log 记着 raw_sha256、raw_object 却没有这一行的情况
-- （DB 有 + 文件无 94,850 条，其中 5,272 条 last_status=ok）。这类"看起来成功
-- 但没有证据"的行必须能被巡检出来、能被合法重取，并且重取得到的是**新的**
-- 采集身份，不能覆盖成"原始响应"。
CREATE TABLE IF NOT EXISTS raw_evidence_gap(
    sha256        TEXT PRIMARY KEY,
    source_id     TEXT,
    key           TEXT,
    url           TEXT,
    http_status   INTEGER,
    last_ok_at    TEXT,
    rows_seen     INTEGER NOT NULL DEFAULT 0,
    state         TEXT NOT NULL DEFAULT 'missing',   -- missing|external_file|recovered|unrecoverable
    attempts      INTEGER NOT NULL DEFAULT 0,
    last_attempt_at TEXT,
    refetched_sha TEXT,
    refetched_at  TEXT,
    note          TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_raw_gap_state ON raw_evidence_gap(state, last_ok_at);

CREATE TABLE IF NOT EXISTS raw_refetch_log(
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    original_sha  TEXT,
    new_sha       TEXT,
    source_id     TEXT,
    key           TEXT,
    url           TEXT,
    status        TEXT NOT NULL,       -- ok|failed
    detail        TEXT,
    at            TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_raw_refetch_at ON raw_refetch_log(at);
