-- 0046: 运行级不可变快照 + 校验批次归属 + 日更互斥
--
-- 背景（第四阶段实测）：run_context 主键是 business_date 且写入用
-- INSERT OR REPLACE，同一天第二次运行会把上一次的上下文覆盖掉；
-- universe_scope 更是先 DELETE 再整批重写。发布历史因此不可复核。
-- 本迁移只新增表/列，不改旧表数据；旧表保留为历史对照，不再作为事实来源。

CREATE TABLE IF NOT EXISTS run_context_v2(
  context_id        TEXT PRIMARY KEY,
  run_id            TEXT NOT NULL,
  screen_run_id     TEXT,
  business_date     TEXT NOT NULL,
  nav_as_of         TEXT,
  metric_as_of      TEXT,
  universe_size     INTEGER,
  covered_on_as_of  INTEGER,
  coverage_pct      REAL,
  universe_hash     TEXT,
  config_hash       TEXT,
  type_codes        TEXT,
  source            TEXT NOT NULL DEFAULT 'universe_v2',
  status            TEXT NOT NULL DEFAULT 'built',
  created_at        TEXT NOT NULL,
  completed_at      TEXT,
  UNIQUE(run_id)
);
CREATE INDEX IF NOT EXISTS idx_run_context_v2_screen ON run_context_v2(screen_run_id);
CREATE INDEX IF NOT EXISTS idx_run_context_v2_bd ON run_context_v2(business_date, created_at);

CREATE TABLE IF NOT EXISTS universe_scope_v2(
  context_id          TEXT NOT NULL,
  fcode               TEXT NOT NULL,
  included            INTEGER NOT NULL,
  reason              TEXT NOT NULL,
  pool                TEXT NOT NULL DEFAULT 'screening',
  estab_date          TEXT,
  first_nav_date      TEXT,
  last_nav_date       TEXT,
  nav_on_date         INTEGER,
  lifecycle_state     TEXT,
  disclosure_expected INTEGER,
  created_at          TEXT NOT NULL,
  PRIMARY KEY(context_id, fcode)
);
CREATE INDEX IF NOT EXISTS idx_universe_scope_v2_inc ON universe_scope_v2(context_id, included);

-- 校验批次：一次 daily / 一次抽样校验 = 一个批次。发布门禁只认
-- 「当前待发布 screen_run 对应的批次」，不再按业务日猜。
CREATE TABLE IF NOT EXISTS validation_batch(
  batch_id       TEXT PRIMARY KEY,
  run_id         TEXT,
  screen_run_id  TEXT,
  business_date  TEXT NOT NULL,
  nav_as_of      TEXT,
  kind           TEXT NOT NULL,
  status         TEXT NOT NULL DEFAULT 'running',
  rows           INTEGER NOT NULL DEFAULT 0,
  started_at     TEXT NOT NULL,
  finished_at    TEXT,
  detail_json    TEXT
);
CREATE INDEX IF NOT EXISTS idx_validation_batch_run ON validation_batch(run_id);
CREATE INDEX IF NOT EXISTS idx_validation_batch_screen ON validation_batch(screen_run_id, kind);
CREATE INDEX IF NOT EXISTS idx_validation_batch_bd ON validation_batch(business_date, kind);

ALTER TABLE nav_cross_check ADD COLUMN batch_id TEXT;
ALTER TABLE nav_cross_check ADD COLUMN run_id TEXT;
ALTER TABLE nav_cross_check ADD COLUMN date_class TEXT;
ALTER TABLE nav_cross_check ADD COLUMN source_vendor_b TEXT;
CREATE INDEX IF NOT EXISTS idx_cross_batch ON nav_cross_check(batch_id);
CREATE INDEX IF NOT EXISTS idx_cross_date_class ON nav_cross_check(business_date, date_class);

-- 历史行：没有 basis 的记录属于 0044 之前的旧语义，明确标 legacy，
-- 不得再被当作「同日严格校验通过」。
UPDATE nav_cross_check SET date_class='legacy'
 WHERE date_class IS NULL AND (basis IS NULL OR basis='');

ALTER TABLE publication ADD COLUMN context_id TEXT;
CREATE INDEX IF NOT EXISTS idx_publication_context ON publication(context_id);

-- A4：screen_run 直接持有 context_id，发布门禁不必靠"当天最新"去猜本轮快照。
-- 旧行保持 NULL：无法被证据证明的历史运行不回填、不伪造。
ALTER TABLE screen_run ADD COLUMN context_id TEXT;
CREATE INDEX IF NOT EXISTS idx_screen_run_context ON screen_run(context_id);

CREATE TABLE IF NOT EXISTS daily_lock(
  lock_name    TEXT PRIMARY KEY,
  owner        TEXT NOT NULL,
  run_id       TEXT,
  host         TEXT,
  pid          INTEGER,
  acquired_at  TEXT NOT NULL,
  heartbeat_at TEXT NOT NULL,
  ttl_seconds  INTEGER NOT NULL,
  released_at  TEXT,
  -- §七.1 fencing：每次接管 +1。旧持有者即使进程还活着，关键写入前校验会拒绝它。
  fence        INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS daily_lock_event(
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  lock_name  TEXT NOT NULL,
  action     TEXT NOT NULL,
  owner      TEXT,
  run_id     TEXT,
  detail     TEXT,
  at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_daily_lock_event_at ON daily_lock_event(lock_name, at);

-- §七.4 raw 证据身份：原始响应与重新抓取的替代响应必须可区分。
-- origin='original' 是采集当时落库的响应；origin='refetch' 是事后重新取得，
-- replaces_sha 指向它替代的原始对象（原件已丢失时该指针是唯一线索）。
ALTER TABLE raw_object ADD COLUMN origin TEXT NOT NULL DEFAULT 'original';
ALTER TABLE raw_object ADD COLUMN replaces_sha TEXT;
