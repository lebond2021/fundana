-- Stage 6.5 §5：正式净值的"日期证据等级"，逐行记录，不只靠批次判定。
--
-- 为什么必须逐行：B1 全市场快照的 showday[0] 是"上游自报当日"，但同一份响应里
-- "已披露且净值没变"与"还没披露、上游仍返回前一天的值"在数值上完全相同
-- （cur == prev == 已确认的上一交易日净值）。批次命中率只能说明整批像不像
-- 正常披露，不能证明某一只基金的这一行属于哪一天。2026-12-09 21:30 轮就写了
-- 7,710 行 12-09 净值，其中 1,059 行属于这种三连平盘形态。
--
-- 取值：
--   change              = 值相对上一已确认净值发生变化，日期由数值本身证明
--   prev_pair           = prev 字段命中上一交易日已确认净值，日期由配对证明
--   flat_unproven       = cur == prev == 上一交易日净值，日期无法用数值证据确定
--   unproven_no_reference = 没有参照净值（新基金/参照日缺行），日期无法确认
--   legacy              = 本迁移之前写入的历史行，未记录证据
--
-- 只加列，不改任何净值数值，不回填历史行为 legacy（不伪造证据）。
ALTER TABLE fund_nav_daily ADD COLUMN date_evidence TEXT;

CREATE INDEX IF NOT EXISTS idx_nav_evidence
    ON fund_nav_daily(nav_date, date_evidence);
