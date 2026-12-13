-- 0069：前瞻观察的时间语义与输入指纹（F-107/F-108/F-109）
--
-- 旧 schema 只有 computed_at / last_computed_at 两个时间戳，语义被三处混用：
--   computed_at       当前结论数值产生的时刻（值变了才写）
--   last_computed_at  最后一次被要求重算的时刻（每轮都写）
-- 缺的是"最后一次尝试"和"最后改值/改状态的时刻"分开，于是 197,394 行出现
-- last_computed_at 晚于 computed_at 最长 40 天，读端无法判断是重算还是改值。
-- 同时补 input_hash：没有输入指纹，两轮之间值变化无法归因。
ALTER TABLE forward_observation ADD COLUMN last_attempted_at TEXT;
ALTER TABLE forward_observation ADD COLUMN last_value_changed_at TEXT;
ALTER TABLE forward_observation ADD COLUMN input_hash TEXT;

UPDATE forward_observation
   SET last_attempted_at = COALESCE(last_computed_at, computed_at),
       last_value_changed_at = computed_at
 WHERE last_attempted_at IS NULL;

ALTER TABLE forward_observation_revision ADD COLUMN new_input_hash TEXT;
