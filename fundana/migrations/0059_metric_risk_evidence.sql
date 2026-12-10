-- F-66（Stage 6.10）：跨缺口最大回撤没有可估计性标记。
--
-- 症状：基金在窗口内缺观测（dropped_obs>0）或按周频/稀疏披露时，mdd_dec 仍然被
-- 当作"完整期间最大回撤"参与分位与评分。实际它只是**已观测点上的**回撤：
-- 两个观测点之间的真实峰谷不可见，回撤只可能被低估。
--
-- 处理：不修改任何已观测回撤数值，只随指标落库证据字段：
--   mdd_observed_only   1 = 回撤仅在已观测点上计算（缺观测/低频/缺口）
--   max_gap_days        窗口内相邻观测的最大日历间隔
--   obs_freq_days       平均观测间隔（span/(n-1)，自然日）
--   risk_estimable      1 = 风险指标可估计；0 = 窗口不足，不得当作 0 风险
--   risk_estimable_reason  不可估计/仅观测的原因标签
-- 排名的正式切换（把 observed_only 排除出风险分位母体）需单独影响分析，本轮不改。
ALTER TABLE fund_metric ADD COLUMN mdd_observed_only INTEGER;
ALTER TABLE fund_metric ADD COLUMN max_gap_days REAL;
ALTER TABLE fund_metric ADD COLUMN obs_freq_days REAL;
ALTER TABLE fund_metric ADD COLUMN risk_estimable INTEGER;
ALTER TABLE fund_metric ADD COLUMN risk_estimable_reason TEXT;
-- F-65（Stage 6.10）：`fund_metric_daily` 从来没有 end_date 列，而 PIT 取数在日常路径上
-- 命中的正是这张日快照（source=daily）。于是 `screen_decision.data_flags.metric_end_date`
-- 对全部基金恒为 null —— 不是某个基金缺数据，而是列根本不存在。
-- 只加列，不改历史行：旧行仍为 null（不得用 as_of 冒充窗口末日），新行带真实末次观测日。
ALTER TABLE fund_metric_daily ADD COLUMN end_date TEXT;
ALTER TABLE fund_metric_daily ADD COLUMN start_date TEXT;
-- F-64（D-66）：`screen_decision.confidence` 实际是 0–100 的数据质量分（饱和值 80.954），
-- 不是置信概率，也不是批次/风格级统计。把语义写进独立列，前端不再按"概率"展示；
-- 旧行 confidence 值原样保留，新列留 NULL（不回填、不伪造当时的语义）。
ALTER TABLE screen_decision ADD COLUMN confidence_scope TEXT;
ALTER TABLE screen_decision ADD COLUMN confidence_available INTEGER;
ALTER TABLE screen_decision ADD COLUMN confidence_unavailable_reason TEXT;
ALTER TABLE screen_decision ADD COLUMN data_quality_score REAL;
