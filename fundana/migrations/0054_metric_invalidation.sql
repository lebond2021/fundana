-- Stage 6.5 §八：指标与输入的失效关联（F-44）。
--
-- 隔离预演事实：给 213907 写入 508 条净值后算出 9 条指标；把 508 条净值全部撤销，
-- 那 9 条 fund_metric 仍然存在，继续参与筛选与 API 展示 —— "有指标行"被当成了
-- "输入有效"。fund_metric 里本来就有 nav_sig（输入净值序列的指纹），但没有任何
-- 地方在输入变化后校验它。
--
-- 处理原则：
--   * 不复用 fund_metric 的删除权限做"改数字"，而是**归档**：失效行整行搬进
--     fund_metric_invalid（保留历史计算证据），再从 fund_metric 删除，读者自然不会
--     再读到它；
--   * 只搬"输入已不可复现"的行（end_date 已不存在于净值表 / nav_sig 不再匹配），
--     不按 fcode 批量清空历史；
--   * Δ 不改 fund_metric 结构，不加 stale_at 之类需要每个读者都改一遍的字段。
CREATE TABLE IF NOT EXISTS fund_metric_invalid AS SELECT * FROM fund_metric WHERE 0;

ALTER TABLE fund_metric_invalid ADD COLUMN invalid_at TEXT;
ALTER TABLE fund_metric_invalid ADD COLUMN invalid_reason TEXT;

CREATE INDEX IF NOT EXISTS idx_metric_invalid_fund
    ON fund_metric_invalid(fcode, period_days, invalid_at);
