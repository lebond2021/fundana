-- 0045: 把 run_context 与当轮 screen_run 关联起来
--
-- 背景（第三阶段 P0-01 最后一公里）：
--   run_context 的主键是 daily 传入的 nav_date（例如 2026-12-07），
--   screen_run.business_date 是任务日（例如 2026-12-08），两者不是同一个日期；
--   而 run_context.run_id 存的是 daily 的 run_id，发布门禁手里只有 screen_run 的
--   run_id。三个 id 互不相通，门禁按任何一个都查不到快照，只能静默重算 freshness，
--   于是同一轮里 screen 记 12-07、gate 算成 12-04，发布被自己的门禁拦住。
--
--   这里只加一列做显式关联，不改任何既有语义；没有这一列的历史库由代码侧
--   runcontext.load_by_run 的 _has_column 分支降级。

ALTER TABLE run_context ADD COLUMN screen_run_id TEXT;
CREATE INDEX IF NOT EXISTS idx_run_context_screen ON run_context(screen_run_id);
