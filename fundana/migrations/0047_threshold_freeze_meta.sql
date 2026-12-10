-- 0047: 记录阈值冻结的结果，包括"跳过冻结"（B1 / F-15）。
--
-- 背景：2026-12-08 07:30 那轮母体为空，freeze_thresholds 被跳过，但跳过这件事
-- 只写在 screen_run.notes 的 JSON 里，screen_batch 上没有痕迹——事后查批次表
-- 只能看到"没有阈值行"，分不清是"从未跑过"还是"跑过但母体为空"。把结果落库后，
-- 看门狗与门禁可以直接读批次状态，不必回头解析 run notes。
ALTER TABLE screen_batch ADD COLUMN freeze_status TEXT;
ALTER TABLE screen_batch ADD COLUMN freeze_detail_json TEXT;

-- 历史批次：有阈值行的视为已冻结，其余保持 NULL（不猜）。
UPDATE screen_batch SET freeze_status='frozen'
 WHERE freeze_status IS NULL
   AND EXISTS (SELECT 1 FROM screen_threshold t WHERE t.batch_id=screen_batch.batch_id);
