-- 0055：多源融合的撤源证据。
--
-- 背景（F-44 / Stage 6.5 §10.1）：多源写 canonical 之后，"关掉一个来源"必须
-- 有可审计的去向。直接 DELETE 会毁掉历史；留在原表又会让指标继续把已撤销的
-- 输入当成有效。所以撤源只做一件事：整行搬到归档表，原表删掉，再由
-- metrics.consistency.sweep 把建立在它上面的指标归档并重算。

CREATE TABLE IF NOT EXISTS fund_nav_retracted (
    fcode        TEXT NOT NULL,
    nav_date     TEXT NOT NULL,
    unit_nav     REAL,
    acc_nav      REAL,
    growth_pct   REAL,
    nav_source   TEXT,
    raw_sha256   TEXT,
    revision_no  INTEGER,
    date_evidence TEXT,
    retracted_at TEXT NOT NULL,
    retract_reason TEXT,
    PRIMARY KEY (fcode, nav_date, retracted_at)
);
CREATE INDEX IF NOT EXISTS idx_nav_retracted_source ON fund_nav_retracted(nav_source);

-- 融合事件：每一次"把某个来源写进 canonical"都留一条，写清做了什么、
-- 跳过了多少冲突、有没有因日期/份额身份拒绝的行。
CREATE TABLE IF NOT EXISTS fusion_event (
    fusion_id    TEXT PRIMARY KEY,
    at           TEXT NOT NULL,
    source       TEXT NOT NULL,
    as_of        TEXT,
    codes        INTEGER,
    inserted     INTEGER,
    skipped_existing INTEGER,
    skipped_future   INTEGER,
    skipped_invalid  INTEGER,
    conflicts    INTEGER,
    retracted    INTEGER,
    dry_run      INTEGER NOT NULL DEFAULT 0,
    note         TEXT
);
CREATE INDEX IF NOT EXISTS idx_fusion_at ON fusion_event(at);
