-- 0064 · 发布口径绑定（F-78 / D-73 方案 A）+ 恢复点台账（F-80）
--
-- 背景：gen100 的 publication.nav_as_of=2026-12-10，而 freshness 的 legacy 有效日
-- 是 2026-12-04（95.09%）、12-10 的全量覆盖率只有 88.88%、到期覆盖率 97.32%。
-- 三个数字挂在同一次发布上却互不可对账。本迁移给每一层都加上"这份发布用的是
-- 哪份覆盖证据"的字段，并把证据本体冻结在 run_context_v2 里。

ALTER TABLE run_context_v2 ADD COLUMN coverage_evidence_json TEXT;
ALTER TABLE run_context_v2 ADD COLUMN coverage_evidence_id TEXT;
ALTER TABLE run_context_v2 ADD COLUMN coverage_as_of TEXT;
ALTER TABLE run_context_v2 ADD COLUMN latest_observed_date TEXT;

ALTER TABLE screen_run ADD COLUMN coverage_as_of TEXT;
ALTER TABLE screen_run ADD COLUMN coverage_evidence_id TEXT;
ALTER TABLE screen_run ADD COLUMN coverage_pct REAL;

ALTER TABLE publication ADD COLUMN coverage_as_of TEXT;
ALTER TABLE publication ADD COLUMN coverage_evidence_id TEXT;
ALTER TABLE publication ADD COLUMN coverage_pct REAL;
ALTER TABLE publication ADD COLUMN coverage_qualified INTEGER;
ALTER TABLE publication ADD COLUMN coverage_basis TEXT;

-- 历史发布资格评估：只追加，不改动 publication 本身
CREATE TABLE IF NOT EXISTS publication_assessment (
    assessment_id      TEXT PRIMARY KEY,
    publication_id     TEXT NOT NULL,
    run_id             TEXT,
    assessed_at        TEXT NOT NULL,
    basis              TEXT NOT NULL,
    verdict            TEXT NOT NULL,
    codes_json         TEXT,
    evidence_id        TEXT,
    target_nav_date    TEXT,
    nav_as_of          TEXT,
    business_date      TEXT,
    coverage_pct       REAL,
    due_pct            REAL,
    legacy_pct         REAL,
    notes              TEXT
);
CREATE INDEX IF NOT EXISTS idx_pub_assess_pub ON publication_assessment(publication_id, assessed_at DESC);

-- 恢复点台账：F-80 的"技术前置守卫"读它，而不是读 AGENTS.md 里的人话规定
CREATE TABLE IF NOT EXISTS recovery_point (
    point_id       TEXT PRIMARY KEY,
    created_at     TEXT NOT NULL,
    kind           TEXT NOT NULL,
    path           TEXT,
    total_bytes    INTEGER,
    schema_version TEXT,
    generation     INTEGER,
    verified       INTEGER NOT NULL DEFAULT 0,
    verified_at    TEXT,
    protected      INTEGER NOT NULL DEFAULT 0,
    includes_raw   INTEGER NOT NULL DEFAULT 0,
    notes          TEXT
);
CREATE INDEX IF NOT EXISTS idx_recovery_point_created ON recovery_point(created_at DESC);
