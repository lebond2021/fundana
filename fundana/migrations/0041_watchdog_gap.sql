-- P0-1：日更看门狗 + 净值缺口队列。
--
-- 问题一：run 只有 running/success/failed 三态。进程被 OOM、容器被重启、
-- 调度器在执行中被 SIGKILL 时，run 永远停在 running：前端一直挂着"运行中"，
-- 看门狗也分不清"真的在跑"和"几小时前就死了"。
-- 做法：加 heartbeat_at，由 RunStages 每落一条阶段刷新；回收条件 =
-- status='running' 且 heartbeat 超过阈值未更新，写 status='abandoned'
-- 并保留原 run_id，便于事后按 run_id 追溯 run_stage 断点。
ALTER TABLE run ADD COLUMN heartbeat_at TEXT;
ALTER TABLE run ADD COLUMN abandon_reason TEXT;
UPDATE run SET heartbeat_at = started_at WHERE heartbeat_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_run_status_started ON run(status, started_at);

-- 问题二：跨多日停机后的中间交易日缺口只对最近一次筛选的 base_pass 候选
-- 回补（collect.nav_backfill_max_funds=200），超出部分既不入库也不排队，
-- 下一轮仍然不知道谁缺。这里把缺口显式排成队列：按 (fcode, gap_date) 去重，
-- 记录尝试次数与最后状态，日更开跑时优先消费，避免"缺口永远静默"。
CREATE TABLE IF NOT EXISTS nav_gap_queue(
    fcode         TEXT NOT NULL,
    gap_date      TEXT NOT NULL,
    attempts      INTEGER NOT NULL DEFAULT 0,
    first_seen_at TEXT NOT NULL,
    last_attempt_at TEXT,
    last_status   TEXT,
    resolved_at   TEXT,
    PRIMARY KEY(fcode, gap_date)
);
CREATE INDEX IF NOT EXISTS idx_nav_gap_open ON nav_gap_queue(resolved_at, gap_date);
