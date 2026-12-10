-- 0050: 向前重发的恢复记录（F-14）
--
-- 回滚不靠改指针、不靠删 publication 行、不靠改旧 generation 编号：
-- 唯一被承认的恢复动作是"用当前数据向前重发一个新 generation"。
-- 但向前重发会按当前库重建产物，与原始归档 revision 未必逐字节相同，
-- 所以必须留一条记录回答三件事：
--   1) 这次恢复期望恢复成什么（expected_json）
--   2) 实际发出来是什么（actual_json），差在哪（diff_json）
--   3) 历史 publication 有没有被动过（history_intact）
CREATE TABLE IF NOT EXISTS publication_recovery (
    recovery_id      TEXT PRIMARY KEY,
    at               TEXT NOT NULL,
    run_id           TEXT NOT NULL,
    from_generation  INTEGER,
    to_generation    INTEGER,
    revision_id      TEXT,
    publication_id   TEXT,
    status           TEXT NOT NULL,          -- matched | drifted | failed | dry_run
    history_intact   INTEGER NOT NULL DEFAULT 1,
    expected_json    TEXT,
    actual_json      TEXT,
    diff_json        TEXT,
    note             TEXT
);
CREATE INDEX IF NOT EXISTS idx_recovery_at ON publication_recovery(at DESC);
CREATE INDEX IF NOT EXISTS idx_recovery_run ON publication_recovery(run_id, at DESC);
