-- Stage 6.3 §十：缺口判定的证据分级与下次复核日。
--
-- 0051 只记 due/not_due/not_expected 三态。生产 1,362 条 not_expected 里大部分
-- 是"按历史间隔推断的非披露日"，不是可证的日历事实；如果不标证据强度，推断
-- 会被当成结论永久排除，who 也无法复核。同理 not_due 必须有明确的下次检查日，
-- 未知披露规则的基金必须按固定周期复核，既不能永久排除，也不能高频请求。
--
-- 本迁移只加列，不改三态语义，不移除任何队列行。
ALTER TABLE nav_gap_queue ADD COLUMN evidence_level TEXT;
ALTER TABLE nav_gap_queue ADD COLUMN next_check_at TEXT;
ALTER TABLE nav_gap_queue ADD COLUMN recheck_reason TEXT;

CREATE INDEX IF NOT EXISTS idx_nav_gap_next_check
    ON nav_gap_queue(next_check_at);
