-- Stage 6.1 §五：缺口队列按"真实预期披露日历"标注状态。
--
-- 旧队列只有 reason/priority/next_attempt_at：三类缺口混在一个窗口里抢名额，
-- 且无法表达"这一天本来就不是披露日"。生产 2,096 条未解决缺口里，实测
-- not_expected 945 / not_due 386 / due 765（stage6/disclosure_shadow_result.json），
-- 也就是说 63% 的重试发给了不该重试的日期。
--
-- 状态列只记录判定结果与依据，不改 attempts / next_attempt_at / gave_up_at，
-- 也不删除任何行——队列仍是完整的审计记录，gave_up 依旧计入未解决。
ALTER TABLE nav_gap_queue ADD COLUMN schedule_class TEXT;
ALTER TABLE nav_gap_queue ADD COLUMN gap_state TEXT;
ALTER TABLE nav_gap_queue ADD COLUMN state_reason TEXT;
ALTER TABLE nav_gap_queue ADD COLUMN state_checked_at TEXT;

CREATE INDEX IF NOT EXISTS idx_nav_gap_state
    ON nav_gap_queue(gap_state, resolved_at);
