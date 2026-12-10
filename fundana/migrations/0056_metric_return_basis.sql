-- F-46/F-47（Stage 6.8）：把收益还原口径与证据等级随指标一起落库。
-- 没有这些列时，事后无法区分"总收益序列算出的 Sharpe"和"单位净值价格代理算出的
-- Sharpe"，两者会被放进同一个分位母体（正式榜要求的正是可比性）。
-- 只加列不改历史行：旧契约（fundana-risk-2026.11.6）的指标保持 NULL，表示"未记录口径"。
ALTER TABLE fund_metric ADD COLUMN return_basis TEXT;
ALTER TABLE fund_metric ADD COLUMN basis_quality TEXT;
ALTER TABLE fund_metric ADD COLUMN return_span_days INTEGER;
ALTER TABLE fund_metric ADD COLUMN dropped_obs INTEGER DEFAULT 0;

ALTER TABLE fund_metric_daily ADD COLUMN return_basis TEXT;
ALTER TABLE fund_metric_daily ADD COLUMN basis_quality TEXT;

CREATE INDEX IF NOT EXISTS idx_metric_basis ON fund_metric(basis_quality);
CREATE INDEX IF NOT EXISTS idx_metric_daily_basis ON fund_metric_daily(basis_quality);
