-- 0070：收益链的公司行为证据列（F-94 / Stage 6.17）
--
-- 事件接入前后必须能回答"这条收益是按事件算的，还是按启发式还原的"。
-- 只加两列：被事件改写的收益行数、窗口内被采用的事件条数。
ALTER TABLE fund_metric ADD COLUMN event_rows INTEGER;
ALTER TABLE fund_metric ADD COLUMN events_applied INTEGER;
ALTER TABLE fund_metric_daily ADD COLUMN event_rows INTEGER;
ALTER TABLE fund_metric_daily ADD COLUMN events_applied INTEGER;
