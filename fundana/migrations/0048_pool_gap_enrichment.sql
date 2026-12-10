-- C 批：三口径基金池（F-04/F-05/F-16）+ 缺口队列增强（F-06）。
--
-- 一、运行上下文要能证明"覆盖率的分母是谁"。
-- 旧表只有 universe_size / coverage_pct 两列，事后无法判断这个分母是
-- 应披露池、筛选池还是 fund 全表——第四阶段 8,088/9,215 的语义争议就是这么来的。
-- 这里把三个池的规模、未知生命周期只数、新基金补全率一并落库，健康页与门禁
-- 读同一行，不再各算一套。
ALTER TABLE run_context_v2 ADD COLUMN screening_size INTEGER;
ALTER TABLE run_context_v2 ADD COLUMN monitor_size INTEGER;
ALTER TABLE run_context_v2 ADD COLUMN unknown_lifecycle INTEGER;
ALTER TABLE run_context_v2 ADD COLUMN pending_size INTEGER;
ALTER TABLE run_context_v2 ADD COLUMN stale_size INTEGER;
ALTER TABLE run_context_v2 ADD COLUMN new_fund_backfill_pct REAL;
ALTER TABLE run_context_v2 ADD COLUMN pools_json TEXT;

-- 二、缺口队列要能表达"为什么入队"与"什么时候再试"。
-- 旧队列只有 (fcode, gap_date, attempts)：三类缺口（当天缺、历史单日缺、
-- 从未有净值）混在一起，退避只能靠 attempts 硬顶，gave_up 之后也无法区分
-- "放弃重试"与"已解决"。
ALTER TABLE nav_gap_queue ADD COLUMN reason TEXT;
ALTER TABLE nav_gap_queue ADD COLUMN priority INTEGER NOT NULL DEFAULT 100;
ALTER TABLE nav_gap_queue ADD COLUMN next_attempt_at TEXT;
ALTER TABLE nav_gap_queue ADD COLUMN gave_up_at TEXT;
ALTER TABLE nav_gap_queue ADD COLUMN context_id TEXT;
UPDATE nav_gap_queue SET reason = COALESCE(reason, 'single_day') WHERE reason IS NULL;
CREATE INDEX IF NOT EXISTS idx_nav_gap_due
    ON nav_gap_queue(resolved_at, next_attempt_at, priority, gap_date);
CREATE INDEX IF NOT EXISTS idx_nav_gap_reason ON nav_gap_queue(reason, resolved_at);
