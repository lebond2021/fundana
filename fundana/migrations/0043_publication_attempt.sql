-- P2-5：发布尝试流水。run.status 只能表达"这一轮日更成功/失败"，无法回答
-- "发布被拦了几次、卡在哪个阶段、上一次成功是哪一轮"。发布是唯一对外可见的动作，
-- 需要一张只追加的表做审计，而不是把细节塞进 run.notes 字符串。
CREATE TABLE IF NOT EXISTS publication_attempt(
  attempt_id  INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id      TEXT NOT NULL,
  started_at  TEXT NOT NULL,
  finished_at TEXT,
  status      TEXT NOT NULL,        -- started / committed / failed
  generation  INTEGER,
  revision_id TEXT,
  stage       TEXT,
  detail      TEXT
);
CREATE INDEX IF NOT EXISTS idx_pub_attempt_run ON publication_attempt(run_id, started_at);
CREATE INDEX IF NOT EXISTS idx_pub_attempt_status ON publication_attempt(status, started_at);
